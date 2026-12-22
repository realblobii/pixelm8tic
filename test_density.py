"""Two panels get equal UV area despite a 4:1 ratio of physical widths."""
import tempfile
from pathlib import Path
from PIL import Image
import numpy as np
from helper import quantize
from density import render

panels = """o Chest
v 0 0 0
v 2 0 0
v 2 2 0
v 0 2 0
vt 0 0
vt 0.5 0
vt 0.5 0.5
vt 0 0.5
f 1/1 2/2 3/3
f 1/1 3/3 4/4
o Lock
v 3 0 0
v 3.5 0 0
v 3.5 0.5 0
v 3 0.5 0
vt 0.5 0.5
vt 1 0.5
vt 1 1
vt 0.5 1
f 5/5 6/6 7/7
f 5/5 7/7 8/8
"""
def test():
    with tempfile.TemporaryDirectory() as folder:
        job=Path(folder)
        (job/'model.obj').write_text(panels)
        (job/'density').write_text('32 1')
        (job/'overrides').write_text('')
        ramp=np.broadcast_to(np.arange(512,dtype='uint8'),(512,512))
        src=Image.fromarray(ramp).convert('RGBA')
        def run(expected):
            out,report=render(src,job,[128,0,1,3,16,5,5,5,0,0,70,1,0],quantize,None,None)
            print(report)
            px=np.asarray(out)
            for row,cols,n in [(384,slice(0,256),expected[0]),(128,slice(256,512),expected[1])]:
                vals=px[row,cols,0]
                assert len(np.unique(vals))==n
                assert np.all(np.ptp(vals.reshape(n,-1),axis=1)==0)
            assert px[10,10,0]==10
        run((64,16))
        (job/'overrides').write_text('Metal=64;Chest=16')
        (job/'mat-3').write_text('2 Metal')
        run((32,32))
        (job/'overrides').write_text('')
        (job/'density').write_text('32 2')
        run((32,8))
if __name__=='__main__':
    test()
