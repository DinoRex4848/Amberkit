"""Running a TensorRT engine on pictures, from Python.

This is the model backend Amberkit uses: TensorRT's Python API with the CUDA
runtime bindings, both installed from pip on Linux and Windows, so nothing has
to be compiled. ``vs_layers.model`` wraps it as a VapourSynth filter.

``Runner`` owns one TensorRT execution context, two CUDA streams (compute and
device-to-host transfer) and several sets of pinned host and device I/O
buffers. While one frame runs on the compute stream, the previous frame copies
back on the transfer stream and into VapourSynth on the CPU — half the VRAM of
two execution contexts, no GPU contention between contexts, and blocking event
sync so waiting threads sleep at 0% CPU instead of spinning.
"""
from __future__ import annotations

import ctypes
import threading
from typing import Any

import numpy as np
import tensorrt as trt
from cuda.bindings import runtime as cr

_H2D = cr.cudaMemcpyKind.cudaMemcpyHostToDevice
_D2H = cr.cudaMemcpyKind.cudaMemcpyDeviceToHost
_EV_FAST = cr.cudaEventDisableTiming
_EV_BLOCK = cr.cudaEventDisableTiming | cr.cudaEventBlockingSync


class CudaError(RuntimeError):
    pass


def _check(result: Any) -> Any:
    err, *rest = result if isinstance(result, tuple) else (result,)
    if err != cr.cudaError_t.cudaSuccess:
        name = cr.cudaGetErrorName(err)[1].decode(errors="replace")
        raise CudaError(f"CUDA reported {name}. Check that the NVIDIA driver is working and the GPU has free memory.")
    return rest[0] if len(rest) == 1 else rest


def use_blocking_sync() -> None:
    """Ask CUDA to sleep waiting threads instead of spinning a CPU core.

    Must be called before the CUDA context is created; harmless if CUDA is
    already active in this process (or if no NVIDIA driver is present).
    """
    try:
        cr.cudaSetDeviceFlags(cr.cudaDeviceScheduleBlockingSync)
    except Exception:  # noqa: BLE001 - best-effort CPU saving before CUDA init
        pass


def _pinned(shape: tuple[int, ...], dtype: np.dtype) -> tuple[int, np.ndarray]:
    size = int(np.prod(shape)) * np.dtype(dtype).itemsize
    ptr = _check(cr.cudaMallocHost(size))
    array = np.frombuffer((ctypes.c_byte * size).from_address(ptr), dtype=dtype).reshape(shape)
    return ptr, array


def load_engine(path: str) -> Any:
    use_blocking_sync()
    with open(path, "rb") as f:
        engine = trt.Runtime(trt.Logger(trt.Logger.ERROR)).deserialize_cuda_engine(f.read())
    if engine is None:
        raise RuntimeError(f"TensorRT could not load the engine {path}. It may be from another TensorRT version; "
                           "delete it and Amberkit builds a new one.")
    return engine


def is_dynamic(engine: Any) -> bool:
    """Whether the engine takes a range of picture sizes (its input's height and width are open)."""
    name = next(engine.get_tensor_name(i) for i in range(engine.num_io_tensors)
                if engine.get_tensor_mode(engine.get_tensor_name(i)) == trt.TensorIOMode.INPUT)
    return any(int(v) < 0 for v in engine.get_tensor_shape(name))


def _prepare_context(engine: Any, shape: tuple[int, int, int] | None):
    """Create and configure one execution context, checking I/O tensors and dynamic bounds."""
    names = [engine.get_tensor_name(i) for i in range(engine.num_io_tensors)]
    inputs = [n for n in names if engine.get_tensor_mode(n) == trt.TensorIOMode.INPUT]
    outputs = [n for n in names if engine.get_tensor_mode(n) == trt.TensorIOMode.OUTPUT]
    if len(inputs) != 1 or len(outputs) != 1:
        raise RuntimeError("The engine must have one input and one output.")
    in_name, out_name = inputs[0], outputs[0]
    in_dtype = np.dtype(trt.nptype(engine.get_tensor_dtype(in_name)))
    out_dtype = np.dtype(trt.nptype(engine.get_tensor_dtype(out_name)))
    context = engine.create_execution_context()
    if context is None:
        raise RuntimeError("TensorRT could not create an execution context. The GPU may be out of memory.")
    if is_dynamic(engine):
        if shape is None:
            raise RuntimeError("A dynamic engine needs the picture size it is to run.")
        low, _, high = engine.get_tensor_profile_shape(in_name, 0)
        if not (low[2] <= shape[1] <= high[2] and low[3] <= shape[2] <= high[3]):
            raise RuntimeError(f"The engine takes pictures from {low[3]}×{low[2]} to {high[3]}×{high[2]}, "
                               f"not {shape[2]}×{shape[1]}.")
        context.set_input_shape(in_name, (1, *shape))
    in_shape = tuple(int(v) for v in context.get_tensor_shape(in_name))[1:]
    out_shape = tuple(int(v) for v in context.get_tensor_shape(out_name))[1:]
    return context, in_name, out_name, in_dtype, out_dtype, in_shape, out_shape


class _Slot:
    """One frame's pinned host and device I/O buffers and sync events."""

    def __init__(self, in_shape: tuple[int, ...], in_dtype: np.dtype,
                 out_shape: tuple[int, ...], out_dtype: np.dtype):
        self.host_in_ptr = 0
        self.host_out_ptr = 0
        self.dev_in = 0
        self.dev_out = 0
        self.comp_done = None
        self.xfer_done = None
        try:
            self.host_in_ptr, self.host_in = _pinned(in_shape, in_dtype)
            self.host_out_ptr, self.host_out = _pinned(out_shape, out_dtype)
            self.dev_in = _check(cr.cudaMalloc(self.host_in.nbytes))
            self.dev_out = _check(cr.cudaMalloc(self.host_out.nbytes))
            self.comp_done = _check(cr.cudaEventCreateWithFlags(_EV_FAST))
            self.xfer_done = _check(cr.cudaEventCreateWithFlags(_EV_BLOCK))
        except Exception:
            self.close()
            raise

    def close(self) -> None:
        if cr is None:
            return
        for attr, fn in (("comp_done", cr.cudaEventDestroy), ("xfer_done", cr.cudaEventDestroy),
                         ("dev_in", cr.cudaFree), ("dev_out", cr.cudaFree),
                         ("host_in_ptr", cr.cudaFreeHost), ("host_out_ptr", cr.cudaFreeHost)):
            val = getattr(self, attr, None)
            if val:
                setattr(self, attr, 0 if isinstance(val, int) else None)
                try:
                    fn(val)
                except Exception:  # noqa: BLE001 - best-effort cleanup during teardown
                    pass


class Runner:
    """One TensorRT execution context fed by ``slots`` I/O buffer sets over two CUDA streams.

    Each caller owns one slot index (so its host and device buffers are never
    touched by another thread). Submitting onto the compute and transfer
    streams takes a short lock (~50 µs); waiting on the slot's blocking event
    happens outside the lock, so the next frame starts on the GPU immediately
    while the previous frame's result copies back to host memory and into
    VapourSynth.
    """

    def __init__(self, engine: Any, shape: tuple[int, int, int] | None = None, slots: int = 2):
        use_blocking_sync()
        self.compute_stream = None
        self.transfer_stream = None
        self.slots: list[_Slot] = []
        self._closed = False
        try:
            (self.context, self._in_name, self._out_name, self.dtype, self.out_dtype,
             self.input_shape, self.output_shape) = _prepare_context(engine, shape)
            self.compute_stream = _check(cr.cudaStreamCreate())
            self.transfer_stream = _check(cr.cudaStreamCreate())
            self._lock = threading.Lock()
            self.slots = [_Slot(self.input_shape, self.dtype, self.output_shape, self.out_dtype)
                          for _ in range(max(1, slots))]
        except Exception:
            self.close()
            raise

    def infer(self, slot_index: int = 0) -> None:
        """Run on ``slots[slot_index].host_in``; the result is in ``slots[slot_index].host_out``."""
        if self._closed:
            raise RuntimeError("TensorRT runner is closed.")
        slot = self.slots[slot_index]
        with self._lock:
            self.context.set_tensor_address(self._in_name, slot.dev_in)
            self.context.set_tensor_address(self._out_name, slot.dev_out)
            _check(cr.cudaMemcpyAsync(slot.dev_in, slot.host_in_ptr, slot.host_in.nbytes, _H2D, self.compute_stream))
            if not self.context.execute_async_v3(self.compute_stream):
                raise RuntimeError("TensorRT could not run the engine on this frame.")
            _check(cr.cudaEventRecord(slot.comp_done, self.compute_stream))
            _check(cr.cudaStreamWaitEvent(self.transfer_stream, slot.comp_done, 0))
            _check(cr.cudaMemcpyAsync(slot.host_out_ptr, slot.dev_out, slot.host_out.nbytes, _D2H,
                                      self.transfer_stream))
            _check(cr.cudaEventRecord(slot.xfer_done, self.transfer_stream))
        _check(cr.cudaEventSynchronize(slot.xfer_done))

    def close(self) -> None:
        if self._closed or cr is None:
            return
        self._closed = True
        for stream in (self.compute_stream, self.transfer_stream):
            if stream:
                try:
                    cr.cudaStreamSynchronize(stream)
                except Exception:  # noqa: BLE001
                    pass
        for slot in self.slots:
            slot.close()
        self.slots.clear()
        for attr in ("compute_stream", "transfer_stream"):
            stream = getattr(self, attr, None)
            if stream:
                setattr(self, attr, None)
                try:
                    cr.cudaStreamDestroy(stream)
                except Exception:  # noqa: BLE001
                    pass

    def __del__(self) -> None:
        self.close()


class Session:
    """Single-slot convenience wrapper around ``Runner`` (used for validation and benchmarks)."""

    def __init__(self, engine: Any, shape: tuple[int, int, int] | None = None):
        self._runner = Runner(engine, shape, slots=1)
        self.context = self._runner.context
        self.dtype = self._runner.dtype
        self.out_dtype = self._runner.out_dtype
        self.input_shape = self._runner.input_shape
        self.output_shape = self._runner.output_shape
        self.stream = self._runner.compute_stream
        slot = self._runner.slots[0]
        self.host_in_ptr, self.host_in = slot.host_in_ptr, slot.host_in
        self.host_out_ptr, self.host_out = slot.host_out_ptr, slot.host_out
        self.dev_in, self.dev_out = slot.dev_in, slot.dev_out

    def infer(self) -> None:
        """Run on ``host_in``; the result is in ``host_out``."""
        if self.host_in is None:
            raise RuntimeError("TensorRT session is closed.")
        self._runner.infer(0)

    def run(self, picture: np.ndarray) -> np.ndarray:
        if self.host_in is None:
            raise RuntimeError("TensorRT session is closed.")
        self.host_in[...] = picture
        self.infer()
        return self.host_out.copy()

    def close(self) -> None:
        self._runner.close()
        self.host_in = self.host_out = None
        self.host_in_ptr = self.host_out_ptr = 0
        self.dev_in = self.dev_out = 0

    def __del__(self) -> None:
        if hasattr(self, "_runner"):
            self._runner.close()
