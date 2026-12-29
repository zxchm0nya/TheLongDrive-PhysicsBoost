from pack import *
import shutil
root=Path.cwd()
with game.open("rb") as source:
 assert hashlib.file_digest(source,"sha256").hexdigest()==SOURCE_SHA256, "Unsupported input"
q=Package(game)
mods={}
for f in Path("modified").rglob("*.gd"):
 p="addons/"+f.relative_to("modified").as_posix()+"c"
 raw=q.read(p)
 verified=un((Path("verify")/(f.name+"c")).read_bytes())
 # Only source columns may change when GDRE rewrites indentation.
 a=un(raw)
 assert len(a)==len(verified)
 changes=[i for i,(x,y) in enumerate(zip(a,verified)) if x!=y]
 lines=int.from_bytes(a[8:12],"little")
 assert not changes or (changes[-1]-changes[0])<lines*8 and all((i-changes[0])%8<2 for i in changes),(p,changes[:6],changes[-6:])
 c=Path("compiled")/(f.name+"c")
 assert c.stat().st_mtime>=f.stat().st_mtime, "Recompile scripts before building"
 data=un(c.read_bytes())
 blob=raw[:8]+struct.pack("<I",len(data))+zstd.ZstdCompressor(level=20).compress(data)
 assert len(blob)<=len(raw) and un(blob)==data
 mods[p]=blob
assert mods.keys()==PATCH_PATHS, "Unexpected patch set"
print("checked original roundtrip and rebuilt",list(mods))
for name in sys.argv[1:]:
 assert name in ["host","client","build"]
 dest=root/name/"TheLongDrive.exe"
 assert dest.resolve()==dest.absolute() and not dest.is_symlink() and dest.resolve()!=game.resolve()
 if not dest.exists():shutil.copyfile(game,dest)
 assert not dest.samefile(game) and dest.stat().st_nlink==1
 target=Package(dest)
 assert target.base==q.base and target.index==q.index and q.d.keys()==target.d.keys()
 target.f.close()
 with dest.open('r+b') as out:
  for p,blob in mods.items():
   pos,size,entry,_,flags=q.d[p]
   assert not flags and target.d[p][0]==pos
   out.seek(pos);out.write(blob.ljust(size,b'\0'))
   out.seek(entry+8);out.write(struct.pack("<Q",len(blob))+hashlib.md5(blob).digest())
 check=Package(dest)
 assert {p for p in q.d if q.d[p]!=check.d[p]}==mods.keys()
 for p in mods:assert check.read(p)==mods[p]
 check.f.close()
 print(dest, 'unchanged records:',len(q.d)-len(mods))
