from pack import Package,game,Path,hashlib,un
dest=Path("build/TheLongDrive.exe")
q,r=Package(game),Package(dest)
changed={p for p in q.d if r.d[p]!=q.d[p]}
assert changed=={"addons/"+f.relative_to("modified").as_posix()+"c" for f in Path("modified").rglob("*.gd")}
assert len(changed)==10 and q.d.keys()==r.d.keys()
assert game.stat().st_size==dest.stat().st_size
slots=[]
for p in changed:
 o,n,i,_,_=q.d[p]
 assert r.d[p][0]==o and r.d[p][1]<=n and r.d[p][2]==i
 assert un(r.read(p))==un((Path("compiled")/Path(p).name).read_bytes())
 assert q.read(p)[:8]==r.read(p)[:8]
 slots.extend([(o,o+n),(i+8,i+32)])
q.f.seek(0)
r.f.seek(0)
orig,new=hashlib.sha256(),hashlib.sha256()
def compare_to(end,same):
 while q.f.tell()<end:
  n=min(end-q.f.tell(),4*1024*1024)
  x,y=q.f.read(n),r.f.read(n)
  assert len(x)==len(y)==n and (not same or x==y),q.f.tell()
  orig.update(x)
  new.update(y)
for start,end in sorted(slots):
 assert q.f.tell()<=start
 compare_to(start,True)
 compare_to(end,False)
compare_to(game.stat().st_size,True)
print("Matched byte-for-byte outside",len(changed),"scripts and their lengths and checksums.")
print("Unchanged records:",len(q.d)-len(changed))
print("Original SHA256",orig.hexdigest())
print("Physics SHA256",new.hexdigest())
