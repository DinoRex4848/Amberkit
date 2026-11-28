"""Running a TensorRT engine on pictures, from Python.

This is the model backend Amberkit uses: TensorRT's Python API with the CUDA
runtime bindings, both installed from pip on Linux and Windows, so nothing has
to be compiled. ``vs_layers.model`` wraps it as a VapourSynth filter.

Each ``Session`` owns one execution context, one CUDA stream and pinned
host buffers, so several can run at once on different frames.
"""
from __future__ import annotations

import ctypes
from typing import Any

import numpy as np
import tensorrt as trt
from cuda.bindings import runtime as cr

_H2D = cr.cudaMemcpyKind.cudaMemcpyHostToDevice
_D2H = cr.cudaMemcpyKind.cudaMemcpyDeviceToHost


class CudaError(RuntimeError):
    pass


def _check(result: Any) -> Any:
    err, *rest = result if isinstance(result, tuple) else (result,)
    if err != cr.cudaError_t.cudaSuccess:
        name = cr.cudaGetErrorName(err)[1].decode(errors="replace")
        raise CudaError(f"CUDA reported {name}. Check that the NVIDIA driver is working and the GPU has free memory.")
    return rest[0] if len(rest) == 1 else rest


def _pinned(shape: tuple[int, ...], dtype: np.dtype) -> tuple[int, np.ndarray]:
    size = int(np.prod(shape)) * np.dtype(dtype).itemsize
    ptr = _check(cr.cudaMallocHost(size))
    array = np.frombuffer((ctypes.c_byte * size).from_address(ptr), dtype=dtype).reshape(shape)
    return ptr, array


def load_engine(path: str) -> Any:
    with open(path, "rb") as f:
        engine = trt.Runtime(trt.Logger(trt.Logger.ERROR)).deserialize_cuda_engine(f.read())
    if engine is None:
        raise RuntimeError(f"TensorRT could not load the engine {path}. It may be from another TensorRT version; "
                           "delete it and Amberkit builds a new one.")
    return engine


class Session:
    """One engine context with its own stream and buffers. Not thread-safe; use one per thread."""

    def __init__(self, engine: Any):
        names = [engine.get_tensor_name(i) for i in range(engine.num_io_tensors)]
        inputs = [n for n in names if engine.get_tensor_mode(n) == trt.TensorIOMode.INPUT]
        outputs = [n for n in names if engine.get_tensor_mode(n) == trt.TensorIOMode.OUTPUT]
        if len(inputs) != 1 or len(outputs) != 1:
            raise RuntimeError("The engine must have one input and one output.")
        self.input_shape = tuple(int(v) for v in engine.get_tensor_shape(inputs[0]))[1:]
        self.output_shape = tuple(int(v) for v in engine.get_tensor_shape(outputs[0]))[1:]
        self.dtype = np.dtype(trt.nptype(engine.get_tensor_dtype(inputs[0])))
        self.out_dtype = np.dtype(trt.nptype(engine.get_tensor_dtype(outputs[0])))
        self.context = engine.create_execution_context()
        self.stream = _check(cr.cudaStreamCreate())
        self.host_in_ptr, self.host_in = _pinned(self.input_shape, self.dtype)
        self.host_out_ptr, self.host_out = _pinned(self.output_shape, self.out_dtype)
        self.dev_in = _check(cr.cudaMalloc(self.host_in.nbytes))
        self.dev_out = _check(cr.cudaMalloc(self.host_out.nbytes))
        self.context.set_tensor_address(inputs[0], self.dev_in)
        self.context.set_tensor_address(outputs[0], self.dev_out)

    def infer(self) -> None:
        """Run on ``host_in``; the result is in ``host_out``."""
        _check(cr.cudaMemcpyAsync(self.dev_in, self.host_in_ptr, self.host_in.nbytes, _H2D, self.stream))
        if not self.context.execute_async_v3(self.stream):
            raise RuntimeError("TensorRT could not run the engine on this frame.")
        _check(cr.cudaMemcpyAsync(self.host_out_ptr, self.dev_out, self.host_out.nbytes, _D2H, self.stream))
        _check(cr.cudaStreamSynchronize(self.stream))

    def run(self, picture: np.ndarray) -> np.ndarray:
        self.host_in[...] = picture
        self.infer()
        return self.host_out.copy()
