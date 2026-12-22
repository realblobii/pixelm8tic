from helper import quantize, Image, np, colors
from pathlib import Path
from tempfile import TemporaryDirectory

x = np.random.default_rng(4).integers(0,256,(48,96,4),dtype='uint8')
im = Image.fromarray(x)
def run(mode=0,n=16,preset=0,d=1,soft=1,h=0,small=1,path=None):
    return quantize(im,[32,h,soft,mode,n,2,3,4,preset,d,80,1,small],path,path)

for n in (2,16,256):
    q = run(n=n)
    assert q.size == (32,16)
    assert len(q.convert('RGB').getcolors(257)) <= n
assert run(h=12).size == (32,12)
assert run(small=0).size == im.size
assert np.array_equal(run(3,soft=0),im.resize((32,16),Image.Resampling.NEAREST))
for i in range(10):
    q = run(2,preset=i,d=i%4)
    assert set(map(tuple,np.asarray(q)[:,:,:3].reshape(-1,3))) <= set(map(tuple,colors(i)))
for channel,maximum in zip(run(1).split(),[4,8,16]):
    assert len(channel.getcolors()) <= maximum
with TemporaryDirectory() as tmp:
    f = Path(tmp)/'test.png'
    Image.fromarray(np.array([[0,255]],dtype='uint8')).save(f)
    assert len(run(2,preset=10,d=4,path=f).convert('RGB').getcolors())<=2
    Image.new('RGB',(16,4),'red').save(f)
    assert run(2,preset=10,path=f).convert('RGB').getcolors()==[(512,(255,0,0))]
print('Filter checks passed')
