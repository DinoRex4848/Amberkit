// Audio conversions in Tracks: the bitrate a preset gives a track, and Simple mode's choice as Advanced
// arguments. The same rules as core/audio.py, which writes the job's commands.
import type { AudioConvert, AudioFormats } from "./types";

type Format = AudioFormats["formats"][number];

/** kbit/s for a preset and a channel count. A count the data does not list scales from the nearest count
 *  below it (or the smallest), within the encoder's limit for each channel. */
export function bitrate(fmt: Format, quality: string, channels: number): number {
  const table = fmt.bitrates ?? {};
  const counts = Object.keys(table).map(Number).sort((a, b) => a - b);
  if (!counts.length) return 0;
  const ch = Math.max(1, channels || 2);
  if (table[String(ch)]) return table[String(ch)][quality] ?? 0;
  const below = counts.filter((n) => n <= ch);
  const base = below.length ? below[below.length - 1] : counts[0];
  const rate = Math.round(((table[String(base)][quality] ?? 0) * ch) / base / 16) * 16;
  return Math.min(rate, (fmt.max_per_channel ?? rate) * ch);
}

/** Simple mode's choice as FFmpeg arguments, where Advanced starts from. */
export function simpleText(formats: AudioFormats, convert: AudioConvert, channels: number): string {
  const fmt = formats.formats.find((f) => f.id === convert.format);
  if (!fmt) return "";
  return fmt.lossless ? `-c:a ${fmt.ffmpeg}` : `-c:a ${fmt.ffmpeg} -b:a ${bitrate(fmt, convert.quality, channels)}k`;
}

/** The bit depth a FLAC conversion keeps: 16-bit stays 16-bit; deeper, or a lossy source, is kept in 24. */
export function flacDepth(bits: number | undefined): number {
  return bits && bits <= 16 ? 16 : 24;
}
