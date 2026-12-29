from pathlib import Path
import struct,hashlib,sys,os
if not __debug__:
 raise RuntimeError("Run without -O or PYTHONOPTIMIZE: binary checks require assertions")
SOURCE_SHA256 = "4fb6330eb462fd4104775a4f79d497bc94b5de98a08cd4d1f4a69bf1a4e0cbbc"
PATCH_PATHS = frozenset("addons/" + name + ".gdc" for name in (
 "alapok_net/net_body", "alapok_vehicle/vehicle", "alapok_vehicle/vehicle_cargo",
 "tld_items/tld_cacti", "alapok_save/saves", "alapok_terrain/terrain",
 "tld_items/tld_crows", "tld_items/tld_physics_range", "tld_items/tld_metal_cursor",
 "alapok_core/core_settings"))
sys.path.insert(0,"tools/py")
import zstandard as zstd
game=Path(os.environ.get('PHYSICSLAB_SOURCE_EXE',r'D:\Game\The Long Drive\TheLongDrive.exe'))
class Package:
 def __init__(self,path):
  f=self.f=open(path,'rb')
  f.seek(-12,2)
  end=f.tell()
  count,magic=struct.unpack('<Q4s',f.read())
  assert magic==b'GDPC'
  self.base=end-count
  f.seek(self.base)
  magic,fmt,maj,minor,rev,flags,files,index=struct.unpack('<4sIIIIIQQ',f.read(40))
  assert (magic,fmt,maj,minor,flags)==(b'GDPC',4,4,8,2)
  self.files=self.base+files; self.index=self.base+index
  f.seek(self.index)
  self.d={}
  def u():return int.from_bytes(f.read(4),'little')
  for i in range(u()):
   p=f.read(u()).rstrip(b'\0').decode()
   assert p not in self.d, "Duplicate record"
   slot=f.tell()
   o,s,h,fl=struct.unpack('<QQ16sI',f.read(36))
   self.d[p]=(self.files+o,s,slot,h,fl)
  self.stop=f.tell()
 def read(self,p):
  o,s,_,h,_=self.d[p]
  self.f.seek(o);data=self.f.read(s)
  assert hashlib.md5(data).digest()==h,p
  return data
def un(data):
 assert len(data)>=12 and data[:4]==b'GDSC'
 size=int.from_bytes(data[8:12],"little")
 if not size:return data[12:]
 result=zstd.ZstdDecompressor().decompress(data[12:],allow_extra_data=False)
 assert len(result)==size, "Unexpected bytecode length"
 return result
if __name__=="__main__":
 q=Package(game)
 print(q.base,q.files,q.index,q.stop,game.stat().st_size)
 for f in Path("verify").glob("*.gdc"):
  p=next(x for x in q.d if x.endswith("/"+f.name) and x.startswith("addons/"))
  x=q.read(p);y=f.read_bytes(); a=un(x);b=un(y)
  print(p,len(x),len(y),len(a),len(b),x[:12],y[:12],a==b,a[:16],b[:16],next((i for i in range(min(len(a),len(b))) if a[i]!=b[i]),None))
