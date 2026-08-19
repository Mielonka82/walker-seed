#!/usr/bin/env python3
from __future__ import annotations
import argparse, copy, hashlib, json, math, os, random, shutil, sys, tempfile, time
from collections import deque
from pathlib import Path

V = 1
D = 12
CD = 8
RCAP = 96
WCAP = 48
QCAP = 256
MAX_GAIN = 0.018
TAU = (0.17, 0.31, 0.46, 0.61, 0.73, 0.83, 0.90, 0.95, 0.976, 0.989, 0.996)
ESET = tuple(f"e{i:02d}" for i in range(12))


def _root(x=None):
    if x:
        return Path(x).expanduser().resolve()
    return Path(__file__).resolve().with_name(Path(__file__).stem + "_runtime")


def _p(r):
    return {
        "s": r / "state" / "s.json",
        "w": r / "state" / "w.json",
        "l": r / "history" / "x.jsonl",
        "m": r / "recovery" / "m.json",
        "b": r / "recovery" / "before.json",
        "c": r / "config" / "c.json",
        "k": r / "checkpoints",
        "f": r / "forks",
        "e": r / "experiments",
    }


def _jread(p, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return copy.deepcopy(default)


def _jwrite(p, x):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    t = p.with_suffix(p.suffix + ".tmp")
    t.write_text(json.dumps(x, sort_keys=True, separators=(",", ":")), encoding="utf-8")
    os.replace(t, p)


def _line(p, x):
    p = Path(p); p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(x, sort_keys=True, separators=(",", ":")) + "\n")
        f.flush(); os.fsync(f.fileno())


def _h(x):
    if not isinstance(x, (str, bytes)):
        x = json.dumps(x, sort_keys=True, separators=(",", ":"))
    if isinstance(x, str): x = x.encode()
    return hashlib.sha256(x).hexdigest()


def _seed(*x):
    return int(_h("|".join(map(str, x)))[:16], 16)


def _rng(*x):
    return random.Random(_seed(*x))


def _cl(x, a=0.0, b=1.0):
    return max(a, min(b, float(x)))


def _dot(a, b):
    return sum(float(x)*float(y) for x, y in zip(a, b))


def _norm(a):
    return math.sqrt(sum(float(x)*float(x) for x in a))


def _cos(a, b):
    na, nb = _norm(a), _norm(b)
    return _dot(a, b)/(na*nb) if na > 1e-12 and nb > 1e-12 else 0.0


def _soft(v, temp=0.19):
    if not v: return []
    m = max(v); ex = [math.exp((x-m)/max(0.02, temp)) for x in v]; z = sum(ex)
    return [x/z for x in ex]


def _wv(text):
    d = hashlib.sha256(text.encode("utf-8")).digest()
    v = [((d[i] / 255.0)*2.0 - 1.0) for i in range(CD)]
    n = _norm(v) or 1.0
    return [x/n for x in v]


def _rv(rng, n=D):
    v = [rng.uniform(-1, 1) for _ in range(n)]; z = _norm(v) or 1.0
    return [x/z for x in v]


def _g01(seed=73191, n=64):
    q = _rng("w", seed, n)
    nodes = {}
    for i in range(n):
        k = f"n{i:03d}"
        nodes[k] = {"v": [round(q.random(), 8) for _ in range(8)], "z": round(q.uniform(-1,1),8)}
    edges = {k:set() for k in nodes}
    ks = list(nodes)
    for i,k in enumerate(ks):
        for j in (1,2):
            t=ks[(i+j)%n]; edges[k].add(t); edges[t].add(k)
    for _ in range(n*3):
        a,b=q.sample(ks,2); edges[a].add(b); edges[b].add(a)
    return {"v":V,"seed":seed,"home":"n000","nodes":nodes,"edges":{k:sorted(v) for k,v in edges.items()}}


def _g02():
    return {"v":V,"world_seed":73191,"world_nodes":64,"checkpoint_every":25,"min_steps":14,"max_steps":36,"max_gain":MAX_GAIN,"r_cap":RCAP,"w_cap":WCAP}


def _g03(i, rng, parent="seed"):
    return {"id":f"r_{i:04d}","u":_rv(rng),"a":1,"d":0,"age":0,"use":0,"hit":0,"c":0.14,"p":parent,"pr":[],"last":0,"x":0.0}


def _g04(world, seed=19031982):
    q = _rng("s", seed, world["seed"])
    rs = {_g03(i,q)["id"]:_g03(i,q) for i in []}
    rs = {}
    for i in range(12):
        z=_g03(i,q); rs[z["id"]]=z
    return {
        "v":V,"seed":seed,"day":0,"here":world["home"],"home":world["home"],"en":1.0,"sat":0.0,"df":0.0,
        "bh":"GENESIS","hh":"GENESIS","vis":{},"tr":{},"a":[0.78,0.64,0.46,0.42,0.67,0.55],
        "f0":[0.0]*D,"f1":[[0.0]*D for _ in TAU],"f2":[0.0]*len(TAU),
        "r":rs,"w":{},"q":[],"z1":{"t":[0.0]*CD,"e":[],"f":[],"n":0,"o":0,"x":0},
        "z0":{"u":[0.0]*D,"s":0,"m":0.0,"h":0.79},"e":"e00","e_age":0,
        "stats":{"n0":12,"n1":0,"n2":0,"n3":0,"n4":0,"n5":0,"n6":0,"n7":0,"n8":0,"n9":0,"n10":0,"n11":0},
        "disabled":[],"last_route":[],"last_response":[0.0]*CD,"b0":{"uses":0,"flips":0,"n7":0,"max_delta":0.0,"ids":[]}
    }


def _g05(r):
    r.mkdir(parents=True, exist_ok=True)
    P=_p(r)
    for d in (r/"state",r/"history",r/"recovery",r/"config",P["k"],P["f"],P["e"]): d.mkdir(parents=True,exist_ok=True)
    if not P["c"].exists(): _jwrite(P["c"],_g02())
    c=_jread(P["c"],_g02())
    if not P["w"].exists(): _jwrite(P["w"],_g01(c["world_seed"],c["world_nodes"]))
    w=_jread(P["w"],{})
    if not P["s"].exists(): _jwrite(P["s"],_g04(w))
    _g06(r)
    return P,c,w,_jread(P["s"],{})


def _g06(r):
    P=_p(r)
    m=_jread(P["m"],None)
    if not m: return False
    b=_jread(P["b"],None)
    if b is not None: _jwrite(P["s"],b)
    try:
        n=int(m.get("log_size",0))
        if P["l"].exists():
            with P["l"].open("r+b") as f: f.truncate(n)
    except Exception: pass
    try:P["m"].unlink()
    except Exception:pass
    try:P["b"].unlink()
    except Exception:pass
    return True


def _g07(r,s):
    P=_p(r); _jwrite(P["b"],s)
    n=P["l"].stat().st_size if P["l"].exists() else 0
    _jwrite(P["m"],{"day":s["day"]+1,"log_size":n})


def _g08(r,s,row):
    P=_p(r); _jwrite(P["s"],s); _line(P["l"],row)
    for x in (P["m"],P["b"]):
        try:x.unlink()
        except Exception:pass


def _g09(w,a,b):
    if a==b:return 0
    dq=deque([(a,0)]); seen={a}
    while dq:
        x,d=dq.popleft()
        for y in w["edges"].get(x,[]):
            if y==b:return d+1
            if y not in seen:seen.add(y);dq.append((y,d+1))
    return 999


def _g10(w,a,b):
    if a==b:return [a]
    dq=deque([a]); prev={a:None}
    while dq:
        x=dq.popleft()
        for y in w["edges"].get(x,[]):
            if y in prev:continue
            prev[y]=x
            if y==b:
                out=[];z=y
                while z is not None:out.append(z);z=prev[z]
                return list(reversed(out))
            dq.append(y)
    return [a]


def _g11(s,w,node):
    n=w["nodes"][node]; vv=n["v"]; dist=_g09(w,node,s["home"]); visits=s["vis"].get(node,0)
    z=[
        1/(1+visits), abs(vv[0]-0.5)*2, 1/(1+dist), 1-s["en"], s["df"], s["sat"],
        vv[1], vv[2], vv[3], vv[4], vv[5], min(1.0,dist/12.0)
    ]
    return [2*_cl(x)-1 for x in z]


def _g12(s,w,node,vec):
    dist=_g09(w,node,s["home"]); rep=s["vis"].get(node,0)
    novelty=(vec[0]+1)/2; risk=(vec[1]+1)/2
    return 0.68*novelty + 0.46/(1+dist) + 0.18*s["en"] - 0.33*risk - 0.035*math.log1p(rep) - 0.11*s["df"]


def _g13(s):
    return [k for k,v in s["r"].items() if v.get("a") and k not in s["disabled"]]


def _g14(s):
    out=[]
    for k,v in s["w"].items():
        if k in s["disabled"]:continue
        aa=[s["r"].get(x) for x in v.get("m",[])]; aa=[x for x in aa if x and x.get("a")]
        if not aa:continue
        u=[sum(x["u"][i] for x in aa)/len(aa) for i in range(D)]
        out.append((k,u,float(v.get("c",.1))))
    return out


def _g15(s,v):
    e=s.get("e","e00"); z=list(v)
    if e=="e01": z=z[3:]+z[:3]
    elif e=="e02": z=[-x for x in z]
    elif e=="e03": z=[0 if i==max(range(D),key=lambda j:abs(z[j])) else x for i,x in enumerate(z)]
    elif e=="e04": z=[x*(1 if i%2==0 else -1) for i,x in enumerate(z)]
    elif e=="e05": z=list(reversed(z))
    elif e=="e06": z=[0.72*x+0.28*y for x,y in zip(z,s["f1"][4])]
    elif e=="e07": z=[0.45*x+0.55*y for x,y in zip(z,s["f1"][8])]
    elif e=="e08": z=[math.tanh(1.8*x) for x in z]
    elif e=="e09": z=[x if abs(x)>.25 else 0.0 for x in z]
    elif e=="e10": z=[z[(i*5)%D] for i in range(D)]
    elif e=="e11": z=[0.5*z[i]+0.5*z[(i+1)%D] for i in range(D)]
    return z


def _g16(s,v):
    u=s["z0"]["u"]; return _cl(0.5+0.5*math.tanh(_dot(u,v)))


def _g17(s,scored,day,step):
    a=s["a"]; gain=min(MAX_GAIN,MAX_GAIN*_cl(a[2])); audit={"uses":0,"flips":0,"n7":0,"max_delta":0.0,"ids":[]}
    if gain<=1e-12 or "x2" in s["disabled"]:return scored,audit
    ids=_g13(s); ws=_g14(s)
    if not ids and not ws:return scored,audit
    q=_rng("g17",s["bh"],day,step)
    pool=[]
    for k in ids:
        x=s["r"][k]; pool.append((k,x["u"],x.get("c",.1)))
    pool+=ws
    pool.sort(key=lambda x:(-x[2],x[0])); pool=pool[:min(12,len(pool))]
    if len(pool)>4: pool=q.sample(pool,4)
    preds=[]
    for _,_,_,v in scored: preds.append(_g16(s,v))
    if s["z0"]["s"]>=40 and preds and min(preds)>s["z0"]["h"]:
        audit["n7"]=1; s["stats"]["n7"]+=1; return scored,audit
    before=scored[0][1]; out=[]
    for val,node,meta,v in scored:
        z=_g15(s,v); d=0.0
        for k,u,c in pool:
            d += gain*(0.35+0.65*c)*max(-1,min(1,_dot(u,z)/max(1.0,_norm(u))))/max(1,len(pool))
            audit["ids"].append(k)
        key=s["here"]+">"+node; tr=s["tr"].get(key,{})
        d += gain*0.22*math.tanh(float(tr.get("p",0.0)))
        d -= gain*0.28*max(0,_g16(s,v)-0.58)
        audit["max_delta"]=max(audit["max_delta"],abs(d)); out.append((val+d,node,meta,v))
    out.sort(key=lambda x:x[0],reverse=True); audit["uses"]=1
    if out[0][1]!=before:audit["flips"]=1;s["stats"]["n6"]+=1
    for k in set(audit["ids"]):
        if k in s["r"]:s["r"][k]["use"]+=1;s["r"][k]["last"]=day
        elif k in s["w"]:s["w"][k]["use"]=s["w"][k].get("use",0)+1;s["w"][k]["last"]=day
    return out,audit


def _g18(s,w,day,step):
    cand=list(w["edges"][s["here"]]); cand.append(s["here"])
    sc=[]
    for n in cand:
        v=_g11(s,w,n); b=_g12(s,w,n,v); sc.append((b,n,{"dist":_g09(w,n,s["home"]),"vis":s["vis"].get(n,0)},v))
    sc.sort(key=lambda x:x[0],reverse=True)
    sc,a=_g17(s,sc,day,step)
    probs=_soft([x[0] for x in sc],0.20+0.08*s["df"])
    q=_rng("choose",s["bh"],day,step)
    u=q.random(); z=0.0; pick=sc[-1]
    for x,p in zip(sc,probs):
        z+=p
        if u<=z:pick=x;break
    return pick,sc,a


def _g19(s,v):
    s["f0"]=[0.72*x+0.28*y for x,y in zip(s["f0"],v)]
    for i,d in enumerate(TAU):
        s["f1"][i]=[d*x+(1-d)*y for x,y in zip(s["f1"][i],v)]
        s["f2"][i]=_cl(d*s["f2"][i]+(1-d)*min(1,_norm(v)/2.5))


def _g20(s,a,b,v):
    k=a+">"+b; x=s["tr"].setdefault(k,{"n":0,"p":0.0,"d":0.0,"last":0})
    x["n"]+=1; x["p"]=0.91*x["p"]+0.09*(v[2]-v[1]); x["d"]=0.93*x["d"]+0.07*_norm([x-y for x,y in zip(v,s["f0"])]); x["last"]=s["day"]


def _g21(s,day):
    if len(s["r"])>=RCAP:return
    pressure=_norm([x-y for x,y in zip(s["f0"],s["f1"][7])])/math.sqrt(D)
    q=_rng("n0",s["bh"],day,len(s["r"])); chance=_cl(0.035+0.24*pressure)
    if q.random()>chance:return
    u=[0.58*x+0.42*y for x,y in zip(s["f0"],s["f1"][q.randrange(len(TAU))])]
    if _norm(u)<.08:return
    n=_norm(u);u=[x/n for x in u]; i=0
    while f"r_{i:04d}" in s["r"]:i+=1
    s["r"][f"r_{i:04d}"]={"id":f"r_{i:04d}","u":u,"a":1,"d":0,"age":0,"use":0,"hit":0,"c":0.08+0.18*pressure,"p":"field","pr":[],"last":day,"x":pressure}
    s["stats"]["n0"]+=1


def _g22(s,day):
    active=_g13(s); floor=max(8,min(24,len(s["r"])//4)); q=_rng("life",s["bh"],day)
    sig=[0.62*x+0.38*y for x,y in zip(s["f0"],s["f1"][5])]
    ct=s["z1"]["t"]
    cv=[ct[i%CD] for i in range(D)]
    for k,x in sorted(s["r"].items()):
        x["age"]+=1; res=abs(_cos(x["u"],sig)); cr=abs(_cos(x["u"],cv)) if _norm(cv)>.01 else 0.0
        if x.get("a"):
            x["c"]=_cl(0.985*x.get("c",.1)+0.015*(0.45*res+0.30*cr+0.25*min(1,x.get("use",0)/20)))
            idle=day-int(x.get("last",0)); p=_cl(0.002+0.045*max(0,idle-8)/32+0.025*(1-res))
            if len(active)>floor and q.random()<p:
                x["a"]=0;x["d"]+=1;s["stats"]["n1"]+=1;active.remove(k)
        else:
            p=_cl(0.004+0.12*res+0.12*cr+0.02*s["a"][0])
            if q.random()<p:
                x["a"]=1;x["last"]=day;x["c"]=_cl(x.get("c",.1)+.025);s["stats"]["n2"]+=1;active.append(k)
    if len(s["r"])>=RCAP and q.random()<0.10:
        cand=sorted(s["r"].values(),key=lambda x:(x.get("a",0),x.get("c",0),x.get("last",0)))[:12]
        if cand:
            x=q.choice(cand); old={"u":x["u"],"c":x.get("c",0),"day":day}; x.setdefault("pr",[]).append(old);x["pr"]=x["pr"][-8:]
            u=[0.52*a+0.30*b+0.18*c for a,b,c in zip(x["u"],s["f0"],s["f1"][6])];n=_norm(u) or 1;x["u"]=[z/n for z in u];x["a"]=1;x["last"]=day;s["stats"]["n3"]+=1


def _g23(s,day):
    ids=_g13(s); q=_rng("n5",s["bh"],day)
    if len(ids)<2:return
    if q.random()>0.23:return
    a,b=q.sample(ids,2); key="w_"+_h("|".join(sorted((a,b))))[:8]
    if key not in s["w"]:
        if len(s["w"])<WCAP:
            s["w"][key]={"id":key,"m":sorted((a,b)),"c":0.08,"use":0,"last":day,"pr":[]};s["stats"]["n5"]+=1
        else:
            x=sorted(s["w"].values(),key=lambda z:(z.get("c",0),z.get("last",0)))[0]
            x.setdefault("pr",[]).append({"m":x["m"],"c":x.get("c",0),"day":day});x["pr"]=x["pr"][-8:];x["m"]=sorted((a,b));x["last"]=day;x["c"]=0.08;s["stats"]["n4"]+=1


def _g24(s,day):
    c=s["z1"]; due=[x for x in c["f"] if int(x["day"])<=day];c["f"]=[x for x in c["f"] if int(x["day"])>day]
    for x in due:
        v=x["v"]; amp=float(x["amp"]); c["t"]=[_cl(0.78*a+amp*b,-1,1) for a,b in zip(c["t"],v)];c["e"].append({"day":day,"src":x["src"],"id":x["id"],"amp":round(amp,8)});c["n"]+=1;c["o"]+=int(x["src"]=="o");c["x"]+=int(x["src"]=="x")
    c["e"]=c["e"][-96:]
    return due


def _g25(s):
    s["z1"]["t"]=[0.82*x for x in s["z1"]["t"]]


def _g26(s,route):
    raw={"r":route,"en":round(s["en"],8),"df":round(s["df"],8),"sat":round(s["sat"],8),"a":[round(x,8) for x in s["a"]],"bh":s["bh"],"n":len(_g13(s)),"w":len(s["w"])}
    v=_wv(_h(raw));s["last_response"]=v;return v


def _g27(s,day,v):
    q=_rng("g27",s["bh"],day,_h(v)); u0=_norm(s["z1"]["t"])/math.sqrt(CD)
    p=_cl(0.045+0.11*s["a"][3]+0.08*u0)
    if q.random()>p:return None
    delay=q.choice((3,5,8,13)); op=q.randrange(4); z=list(v)
    if op==0:z=z[2:]+z[:2]
    elif op==1:z=[-x for x in z]
    elif op==2:z=[0.6*z[i]+0.4*s["z1"]["t"][i] for i in range(CD)]
    else:z=[z[(i*3)%CD] for i in range(CD)]
    n=_norm(z) or 1;z=[x/n for x in z];amp=_cl(0.18+0.52*q.random())
    x={"day":day+delay,"v":z,"amp":amp,"src":"o","id":"c_"+_h([day,z,amp])[:10]};s["z1"]["f"].append(x);s["z1"]["f"]=sorted(s["z1"]["f"],key=lambda y:(y["day"],y["id"]))[-64:]
    return {"day":x["day"],"id":x["id"],"amp":round(amp,8)}


def _g28(s,day,audit,route):
    ids=sorted(set(audit.get("ids",[])))[:12]
    if not ids:return
    q=_rng("q",s["bh"],day,len(s["q"])); due=day+q.choice((2,3,5,8,13))
    s["q"].append({"due":due,"ids":ids,"en":s["en"],"df":s["df"],"route":_h(route)[:12]});s["q"]=s["q"][-QCAP:]


def _g29(s,day):
    ready=[x for x in s["q"] if x["due"]<=day]; keep=[x for x in s["q"] if x["due"]>day]
    if not ready:return 0,0
    cap=max(1,int(1+7*s["a"][3])); take=ready[:cap];keep+=ready[cap:];s["q"]=keep[-QCAP:]
    pos=neg=0
    for x in take:
        now=0.62*s["en"]-0.38*s["df"];then=0.62*x["en"]-0.38*x["df"];g=now-then
        sign=1 if g>=-.015 else -1
        for k in x["ids"]:
            z=s["r"].get(k) or s["w"].get(k)
            if not z:continue
            if sign>0:z["c"]=_cl(z.get("c",.1)+.012);z["hit"]=z.get("hit",0)+1;pos+=1
            else:z["c"]=_cl(z.get("c",.1)-.022);neg+=1
        v=[_cl((s["f0"][i]-s["f1"][5][i]),-1,1) for i in range(D)];pred=_g16(s,v);target=_cl(0.5+0.4*max(0,-g));err=target-pred;lr=.045
        s["z0"]["u"]=[_cl(u+lr*err*z,-2,2) for u,z in zip(s["z0"]["u"],v)];s["z0"]["s"]+=1;s["z0"]["m"]=0.96*s["z0"]["m"]+0.04*target;s["stats"]["n8"]+=1
    return pos,neg


def _g30(s,day,due_n,pos,neg):
    u1=_norm(s["f0"])/math.sqrt(D); u2=sum(s["f2"])/len(s["f2"]); u3=_norm(s["z1"]["t"])/math.sqrt(CD); u4=min(1,len(s["q"])/QCAP)
    tt=[_cl(.35+.55*u1),_cl(.62-.28*u2+.10*u1),_cl(.34+.22*(1-u4)+.10*u3),_cl(.30+.55*u4),_cl(.56+.24*u2-.16*u4),_cl(.40+.38*u3+.10*u1)]
    rates=(.018,.010,.013,.016,.011,.015)
    s["a"]=[_cl(x+r*(t-x),.08,.94) for x,t,r in zip(s["a"],tt,rates)]
    if s["a"][1]<.36:s["stats"]["n9"]+=1
    s["e_age"]+=1
    if s["e_age"]>=max(3,int(4+17*(1-s["a"][0]))):
        q=_rng("e",s["bh"],day,s["e"]);s["e"]=q.choice(ESET);s["e_age"]=0


def _g31(s,w,day,step):
    prev=s["here"]; (val,node,meta,v),sc,audit=_g18(s,w,day,step);s["here"]=node;s["vis"][node]=s["vis"].get(node,0)+1
    moved=node!=prev; risk=(v[1]+1)/2; cost=.010+.018*risk+(.008 if moved else .003);s["en"]=_cl(s["en"]-cost);s["sat"]=_cl(.90*s["sat"]+.10*((v[0]+1)/2));s["df"]=_cl(.86*s["df"]+.14*(.5*((v[0]+1)/2)+.5*risk))
    _g20(s,prev,node,v);_g19(s,v);s["stats"]["n11"]+=1
    event={"i":step,"a":prev,"b":node,"en":round(s["en"],8),"df":round(s["df"],8),"f":audit["flips"],"r":audit["n7"],"md":round(audit["max_delta"],10)}
    core={"p":prev,"n":node,"en":round(s["en"],10),"df":round(s["df"],10),"sat":round(s["sat"],10),"d":day,"i":step}
    s["bh"]=_h(s["bh"]+json.dumps(core,sort_keys=True,separators=(",",":")));s["hh"]=_h(s["hh"]+json.dumps({**core,"a":audit},sort_keys=True,separators=(",",":")))
    return event,audit


def _g32(r,min_steps=None,max_steps=None,quiet=False):
    P,c,w,s=_g05(r);_g07(r,s);day=s["day"]+1;s["day"]=day;s["stats"]["n10"]+=1
    due=_g24(s,day);_g25(s);pos,neg=_g29(s,day)
    lo=int(min_steps or c["min_steps"]);hi=int(max_steps or c["max_steps"]);q=_rng("budget",s["bh"],day);budget=q.randint(lo,hi)
    route=[s["here"]];events=[];agg={"uses":0,"flips":0,"n7":0,"max_delta":0.0,"ids":[]}
    for i in range(budget):
        e,a=_g31(s,w,day,i);events.append(e);route.append(s["here"])
        for k in ("uses","flips","n7"):agg[k]+=a[k]
        agg["max_delta"]=max(agg["max_delta"],a["max_delta"]);agg["ids"]+=a["ids"]
        if s["en"]<.12:break
    if s["here"]!=s["home"]:
        rp=_g10(w,s["here"],s["home"])[1:]
        for n in rp:
            i=len(events); prev=s["here"];v=_g11(s,w,n);s["here"]=n;s["vis"][n]=s["vis"].get(n,0)+1;s["en"]=_cl(s["en"]-.012-.010*((v[1]+1)/2));s["df"]=_cl(.90*s["df"]+.10*((v[1]+1)/2));_g20(s,prev,n,v);_g19(s,v);route.append(n);events.append({"i":i,"a":prev,"b":n,"en":round(s["en"],8),"df":round(s["df"],8),"f":0,"r":0,"md":0.0});s["stats"]["n11"]+=1
            core={"p":prev,"n":n,"en":round(s["en"],10),"df":round(s["df"],10),"d":day,"i":i};s["bh"]=_h(s["bh"]+json.dumps(core,sort_keys=True,separators=(",",":")));s["hh"]=_h(s["hh"]+json.dumps(core,sort_keys=True,separators=(",",":")))
    s["en"]=_cl(s["en"]+0.42);s["sat"]*=.82;s["df"]*=.91
    _g21(s,day);_g22(s,day);_g23(s,day);rv=_g26(s,route);future=_g27(s,day,rv);_g30(s,day,len(due),pos,neg);_g28(s,day,agg,route)
    s["last_route"]=route[-128:];s["b0"]={"uses":agg["uses"],"flips":agg["flips"],"n7":agg["n7"],"max_delta":round(agg["max_delta"],12),"ids":sorted(set(agg["ids"]))[:32]}
    row={"v":V,"day":day,"home":s["here"]==s["home"],"n11":len(events),"route":route,"en":round(s["en"],8),"df":round(s["df"],8),"r0":len(_g13(s)),"r1":len(s["r"]),"w":len(s["w"]),"q":len(s["q"]),"a":[round(x,8) for x in s["a"]],"c0":[x["id"] for x in due],"f":future,"b0":s["b0"],"q0":{"p":pos,"n":neg},"bh":s["bh"],"hh":s["hh"]}
    _g08(r,s,row)
    if c.get("checkpoint_every",0) and day%c["checkpoint_every"]==0:_g33(r,f"auto_{day:06d}")
    if not quiet:print(json.dumps(row,indent=2,sort_keys=True))
    return row


def _g33(r,name=None):
    P,c,w,s=_g05(r); name=name or f"day_{s['day']:06d}"; d=P["k"]/name; d.mkdir(parents=True,exist_ok=True)
    for key in ("s","w","c"):
        shutil.copy2(P[key],d/P[key].name)
    if P["l"].exists():shutil.copy2(P["l"],d/P["l"].name)
    meta={"v":V,"day":s["day"],"bh":s["bh"],"hh":s["hh"],"state_sha":_h(P["s"].read_bytes()),"name":name};_jwrite(d/"meta.json",meta);return d


def _g34(src,dst):
    src=Path(src);dst=Path(dst)
    if dst.exists():shutil.rmtree(dst)
    dst.mkdir(parents=True)
    for sub in ("state","history","config"):
        if (src/sub).exists():shutil.copytree(src/sub,dst/sub)
    for sub in ("recovery","checkpoints","forks","experiments"):(dst/sub).mkdir(parents=True,exist_ok=True)


def _g35(r):
    P,c,w,s=_g05(r)
    out={"v":V,"root":str(r),"day":s["day"],"here":s["here"],"home":s["home"],"energy":round(s["en"],8),"deformation":round(s["df"],8),"r":{"active":len(_g13(s)),"total":len(s["r"])},"w":len(s["w"]),"q":len(s["q"]),"a":[round(x,8) for x in s["a"]],"z1":{"t":round(_norm(s["z1"]["t"])/math.sqrt(CD),8),"e":s["z1"]["n"],"o":s["z1"]["o"],"external":s["z1"]["x"],"f":len(s["z1"]["f"])},"stats":s["stats"],"b0":s["b0"],"bh":s["bh"],"hh":s["hh"]}
    return out


def _g36(r,text=None,vector=None,amp=.32,delay=1):
    P,c,w,s=_g05(r)
    if vector is not None:
        v=[float(x) for x in vector]
        if len(v)!=CD:raise SystemExit(f"vector needs {CD} numbers")
        n=_norm(v) or 1.0;v=[x/n for x in v];digest=_h(v)
    else:
        text=text or "";v=_wv(text);digest=_h(text)
    x={"day":s["day"]+max(1,int(delay)),"v":v,"amp":_cl(amp,0,.8),"src":"x","id":"c_"+digest[:10]};s["z1"]["f"].append(x);s["z1"]["f"]=sorted(s["z1"]["f"],key=lambda y:(y["day"],y["id"]))[-64:];_jwrite(P["s"],s)
    return {"scheduled_day":x["day"],"id":x["id"],"digest":digest,"amp":x["amp"],"vector":[round(z,8) for z in v]}


def _g37(r,k):
    P,c,w,s=_g05(r)
    if k in s["r"]:return s["r"][k]
    if k in s["w"]:return s["w"][k]
    if k.startswith("a") and k[1:].isdigit():
        i=int(k[1:]);return {"id":k,"value":s["a"][i]} if 0<=i<len(s["a"]) else None
    if k=="q":return s["q"]
    if k=="z1":return s["z1"]
    if k=="z0":return s["z0"]
    if k=="tr":return s["tr"]
    return None


def _g38(r,target,days=5):
    P,c,w,s=_g05(r); stamp=f"ablate_{target.replace('/','_')}_{s['day']:06d}_{int(time.time())}"; base=P["e"]/stamp;on=base/"on";off=base/"off";_g34(r,on);_g34(r,off)
    ps=_p(off);so=_jread(ps["s"],{});so.setdefault("disabled",[]).append(target);so["disabled"]=sorted(set(so["disabled"]));_jwrite(ps["s"],so)
    A=[];B=[]
    for _ in range(days):A.append(_g32(on,quiet=True));B.append(_g32(off,quiet=True))
    sa=_jread(_p(on)["s"],{});sb=_jread(_p(off)["s"],{})
    out={"target":target,"start_day":s["day"],"n10":days,"route_diff_days":sum(a["route"]!=b["route"] for a,b in zip(A,B)),"behavioral_equal":sa["bh"]==sb["bh"],"history_equal":sa["hh"]==sb["hh"],"on":{"day":sa["day"],"bh":sa["bh"],"hh":sa["hh"]},"off":{"day":sb["day"],"bh":sb["bh"],"hh":sb["hh"]},"path":str(base)};_jwrite(base/"result.json",out);return out


def _g39(r,days=3):
    P,c,w,s=_g05(r);base=P["e"]/f"replay_{s['day']:06d}_{int(time.time())}";a=base/"a";b=base/"b";_g34(r,a);_g34(r,b);A=[];B=[]
    for _ in range(days):A.append(_g32(a,quiet=True));B.append(_g32(b,quiet=True))
    sa=_jread(_p(a)["s"],{});sb=_jread(_p(b)["s"],{})
    out={"start_day":s["day"],"n10":days,"rows_equal":A==B,"state_equal":sa==sb,"behavioral_equal":sa["bh"]==sb["bh"],"history_equal":sa["hh"]==sb["hh"],"path":str(base)};_jwrite(base/"result.json",out);return out


def _g40():
    with tempfile.TemporaryDirectory(prefix="walker_seed_test_") as td:
        r=Path(td)/"r";P,c,w,s=_g05(r)
        assert s["day"]==0 and s["here"]==s["home"] and len(s["r"])==12
        rows=[_g32(r,8,12,True) for _ in range(8)]
        assert all(x["home"] for x in rows)
        st=_g35(r);assert st["day"]==8 and st["r"]["total"]>=12
        z=_g36(r,"hello",amp=.4);assert len(z["vector"])==CD
        _g32(r,8,12,True);assert _g35(r)["z1"]["e"]>=1
        rp=_g39(r,2);assert rp["rows_equal"] and rp["state_equal"]
        ab=_g38(r,"x2",2);assert ab["start_day"]==9
        cp=_g33(r,"t");assert (cp/"meta.json").exists()
        return {"ok":True,"day":_g35(r)["day"],"r":_g35(r)["r"],"w":_g35(r)["w"],"replay":rp,"ablation":ab}


def main():
    ap=argparse.ArgumentParser(prog=Path(__file__).name,description="Walker Seed")
    ap.add_argument("--root",default=None)
    sp=ap.add_subparsers(dest="cmd")
    sp.add_parser("init")
    p=sp.add_parser("run");p.add_argument("--days",type=int,default=1);p.add_argument("--min-steps",type=int);p.add_argument("--max-steps",type=int);p.add_argument("--quiet",action="store_true")
    sp.add_parser("status")
    p=sp.add_parser("contact");p.add_argument("text",nargs="?");p.add_argument("--vector",nargs=CD,type=float);p.add_argument("--amp",type=float,default=.32);p.add_argument("--delay",type=int,default=1)
    p=sp.add_parser("inspect");p.add_argument("id")
    p=sp.add_parser("checkpoint");p.add_argument("--name")
    p=sp.add_parser("fork");p.add_argument("name")
    p=sp.add_parser("ablate");p.add_argument("target");p.add_argument("--days",type=int,default=5)
    p=sp.add_parser("replay");p.add_argument("--days",type=int,default=3)
    p=sp.add_parser("reset");p.add_argument("--yes",action="store_true")
    sp.add_parser("selftest")
    a=ap.parse_args();r=_root(a.root)
    if a.cmd in (None,"status"):
        print(json.dumps(_g35(r),indent=2,sort_keys=True));return
    if a.cmd=="init":
        _g05(r);print(json.dumps(_g35(r),indent=2,sort_keys=True));return
    if a.cmd=="run":
        _g05(r)
        for _ in range(max(1,a.days)):_g32(r,a.min_steps,a.max_steps,a.quiet)
        if a.quiet:print(json.dumps(_g35(r),indent=2,sort_keys=True))
        return
    if a.cmd=="contact":print(json.dumps(_g36(r,a.text,a.vector,a.amp,a.delay),indent=2,sort_keys=True));return
    if a.cmd=="inspect":print(json.dumps(_g37(r,a.id),indent=2,sort_keys=True));return
    if a.cmd=="checkpoint":print(str(_g33(r,a.name)));return
    if a.cmd=="fork":
        P,c,w,s=_g05(r);d=P["f"]/a.name;_g34(r,d);print(json.dumps({"path":str(d),"run":f"python {Path(__file__).name} --root {d} run --days 10"},indent=2));return
    if a.cmd=="ablate":print(json.dumps(_g38(r,a.target,a.days),indent=2,sort_keys=True));return
    if a.cmd=="replay":print(json.dumps(_g39(r,a.days),indent=2,sort_keys=True));return
    if a.cmd=="reset":
        if not a.yes:raise SystemExit("use reset --yes")
        if r.exists():shutil.rmtree(r)
        _g05(r);print(json.dumps(_g35(r),indent=2,sort_keys=True));return
    if a.cmd=="selftest":print(json.dumps(_g40(),indent=2,sort_keys=True));return

if __name__=="__main__":main()
