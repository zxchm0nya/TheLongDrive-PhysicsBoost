from pathlib import Path
import csv,statistics

def parse(tag,patched):
 def read(role):
  return Path(f'{tag}.{role}.out').read_text(encoding="utf-8",errors="replace").splitlines()
 host,client=read("host"),read("client")
 assert "HOST_SEED 887220" in host and any(x.startswith("FINISH ") and x.endswith(" failures []") for x in host)
 assert not any(x.startswith("FAIL") for x in client)
 for lines,mode in [(host,"false"),(client,"true")]:
  assert f"PATCH {str(patched).lower()} CLIENT {mode}" in lines
 scene=[s for s in client if s.startswith(("SCENE ","CAMERA "))]
 assert len(scene)==2 and "active true" in scene[0] and "shadow true" in scene[1]
 rows=[]
 for s in client:
  if s.startswith("RESULT "):
   a=s.split()
   d=dict(zip(a[::2],a[1::2]))
   assert d["peers"]=="2"
   rows.append({"version":tag,**d})
 assert len(rows)==3
 return scene,rows

scene,stock=parse("fixedstock",False)
newscene,mod=parse("fixedmod",True)
assert scene==newscene,(scene,newscene)
print(*scene,sep="\n")
with open("results.csv","w",encoding="utf-8",newline="") as f:
 w=csv.DictWriter(f,fieldnames=stock[0].keys())
 w.writeheader()
 w.writerows(stock+mod)
for k in ["fps","p99_ms","physics_ms","asleep"]:
 a,b=[statistics.mean(float(d[k]) for d in series) for series in (stock,mod)]
 print(k,round(a,3),round(b,3),f"{(b/a-1)*100:+.2f}%" if a else "")
