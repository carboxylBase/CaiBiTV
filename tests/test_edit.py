import json
import subprocess
import unittest
import tempfile
import wave
import zipfile
from pathlib import Path
from unittest.mock import patch
from PIL import Image

from caibitv.edit import timeline, FPS, FF, NO_WINDOW, make, dimensions, media
from caibitv.inputs import get_demo,natural
from caibitv.swing import render
from caibitv.workflow import cached

class EditTests(unittest.TestCase):
    @staticmethod
    def sample(path, size):
        subprocess.run([FF, '-nostdin', '-y', '-loglevel', 'error', '-f', 'lavfi',
                        '-i', f'color=c=blue:size={size}:rate=30:duration=3',
                        '-c:v', 'libx264', '-threads', '1', str(path)],
                       stdin=subprocess.DEVNULL, capture_output=True, check=True,
                       creationflags=NO_WINDOW, timeout=20)

    def test_dimensions_share_probe_and_refresh(self):
        with tempfile.TemporaryDirectory() as d:
            clip=Path(d)/'video.mp4'
            self.sample(clip, '320x180')
            with patch('caibitv.edit.subprocess.run', wraps=subprocess.run) as run:
                self.assertEqual(dimensions(clip), (320,180))
                self.assertEqual(media(clip), (3.,False))
                self.assertEqual(dimensions(str(clip)), (320,180))
                self.assertEqual(run.call_count, 1)
                self.assertEqual(run.call_args.kwargs['creationflags'], NO_WINDOW)
            self.sample(clip, '640x360')
            self.assertEqual(dimensions(clip), (640,360))

    def test_export_sizes_and_metadata(self):
        player=dict(name='test', k=0, d=1, deaths=[dict(round=1,tick=10)])
        with tempfile.TemporaryDirectory() as d, patch('caibitv.edit.OUTPUT',Path(d)), \
                patch('caibitv.edit.WORK',Path(d)):
            clip=Path(d)/'video.mp4'
            self.sample(clip, '320x240')
            cover=Path(d)/'intro.png'
            Image.new("RGB", (320,180)).save(cover)
            music=Path(d)/'swing.wav'
            render(music,6.,192)
            for width,height in ((1280,720), (1920,1080), (2560,1440)):
                with self.subTest(height=height):
                    options={} if height==720 else {'height':height}
                    path=make({'map':'test'}, player, [(clip,2.3)], lambda _:None,
                              bpm=192, beats=8, intro=cover, music=music, **options)
                    self.assertEqual(dimensions(path), (width,height))
                    self.assertTrue(media(path)[1])
                    info=json.loads(path.with_suffix('.json').read_text(encoding='utf8'))
                    self.assertEqual(info['resolution'], [width,height])
                    self.assertEqual(info['source_resolutions'], [[320,240]])
                    self.assertEqual(info['timeline'][0]['source_resolution'], [320,240])

    def test_reject_unknown_resolution(self):
        for invalid in (0,800,'720',2160):
            with self.assertRaisesRegex(ValueError, '导出高度'):
                make({}, {}, [], None, height=invalid)

    def test_grid(self):
        plan=timeline([dict(round=n,tick=n*1000) for n in range(1,19)])
        self.assertEqual(plan[0]['start'],round(8*60*FPS/126))
        self.assertEqual(plan[-1]['end'],round(188*60*FPS/126))
        self.assertEqual([e["round"] for e in plan], list(range(1,19)))
        for a,b in zip(plan,plan[1:]):
            self.assertEqual(a['end'],b['start'])
            self.assertLessEqual(abs(a['end']-a['hit']-60*FPS/126),1)
    def test_empty_and_bad_tempo(self):
        with self.assertRaises(ValueError): timeline([])
        for bad in (0,float("nan"),300):
            with self.assertRaises(ValueError): timeline([dict(round=1,tick=1)],bad)
    def test_natural_order(self):
        self.assertEqual([x.name for x in sorted(map(Path,['11.mp4','1.mp4','2.mp4']),key=natural)],['1.mp4','2.mp4','11.mp4'])
    def test_sealed_zip(self):
        with tempfile.TemporaryDirectory() as d,patch('caibitv.inputs.WORK',Path(d)/'scratch'):
            src=Path(d)/'src.zip'
            with zipfile.ZipFile(src,"w") as z:
                z.writestr('../not-here.dem',b'PBDEMS2\x00'+b'\x00'*80)
            path=get_demo(src)
            self.assertTrue(path.is_relative_to(Path(d)/'scratch'))
            self.assertFalse((Path(d)/'not-here.dem').exists())
            with zipfile.ZipFile(src,'a') as z: z.writestr('other.dem',b'')
            with self.assertRaises(ValueError):get_demo(src)
    def test_missing_cache(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(cached(Path(d),dict(id='test',deaths=[{}])),[])
    def test_synth(self):
        with tempfile.TemporaryDirectory() as d:
            file=Path(d)/'swing.wav'
            render(file,2.0,126)
            with wave.open(str(file)) as wav:
                self.assertEqual(wav.getnchannels(),2)
                self.assertEqual(wav.getnframes(),2*wav.getframerate())
                self.assertTrue(any(wav.readframes(5000)))
