"""Exercise the packaged FFmpeg without a display, GPU or goggles."""
import os
from pathlib import Path
import subprocess
import unittest

from goggles_bridge.annexb import AccessUnitStream, is_idr
from goggles_bridge.avi import AviPacketStream
from goggles_bridge.engine import BridgeSettings, MAX_FRAME_BYTES, check_encoder, encoder_command


def synthetic_capture(command, **kwargs):
    # Replace only the D3D11 source and download with generated BGRA frames
    source = 'testsrc2=size=1920x1080:rate=120,format=bgra'
    if '-filter_complex' in command:
        graph = command.index('-filter_complex')+1
        command[graph] = source + ',' + command[graph].split(',', 1)[1].replace('hwdownload,', '')
    else:
        command[command.index('-i')+1] = source
        vf = command.index('-vf')+1
        command[vf] = command[vf].removeprefix('hwdownload,')
    return subprocess.run(command, **kwargs)


@unittest.skipUnless(os.environ.get('GOGGLES_FFMPEG'), 'Set GOGGLES_FFMPEG to test a Windows-compatible FFmpeg build')
class WindowsEncodingTests(unittest.TestCase):
    def test_automatic_encoder_with_real_ffmpeg(self):
        settings = BridgeSettings(None, Path(os.environ['GOGGLES_FFMPEG']), fps=60)
        selected, problem = check_encoder(settings, synthetic_capture, automatic=True)
        self.assertIsNone(problem)
        print(f'Automatic selected {selected.encoder}')

    def test_cpu_frames_reach_both_readers_and_decode(self):
        ffmpeg = Path(os.environ['GOGGLES_FFMPEG'])
        for low_latency, reader in ((True, AviPacketStream()), (False, AccessUnitStream())):
            settings = BridgeSettings(None, ffmpeg, fps=60, keyframe_seconds=1, encoder='x264',
                                      low_latency=low_latency)
            self.assertEqual(check_encoder(settings, synthetic_capture), (settings, None))
            command = encoder_command(settings)
            command[-3:-3] = ['-frames:v', '62']
            result = synthetic_capture(command, capture_output=True, check=True, timeout=30)
            frames = reader.feed(result.stdout)
            frames.extend(reader.finish() or [])
            self.assertEqual(len(frames), 62)
            self.assertTrue(is_idr(frames[0]) and is_idr(frames[60]))
            self.assertLessEqual(max(map(len, frames)), MAX_FRAME_BYTES)
            subprocess.run([str(ffmpeg), '-v', 'error', '-xerror', '-f', 'h264', '-i', '-', '-f', 'null', '-'],
                           input=b''.join(frames), check=True, timeout=30)
