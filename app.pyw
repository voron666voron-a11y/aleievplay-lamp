
import tkinter as tk, json, os, time, hmac, hashlib, urllib.request, math, threading, urllib.parse
from http.server import BaseHTTPRequestHandler,HTTPServer
CFG=os.path.join(os.environ.get('APPDATA',os.path.expanduser('~')),'AleievPlayLamp','config.json'); os.makedirs(os.path.dirname(CFG),exist_ok=True)
def load():
    try: return json.load(open(CFG))
    except: return {"access_id":"","access_secret":"","device_id":"bfa353338ed2181de9sazq","region":"eu","bright":1000,"temp":350}
def save(c): json.dump(c,open(CFG,'w'))
cfg=load()
class Tuya:
    def __init__(s,c): s.c=c; s.token=None; s.exp=0
    def sign(s,m,path,body="",tok=""):
        t=str(int(time.time()*1000)); bh=hashlib.sha256(body.encode()).hexdigest()
        msg=s.c['access_id']+tok+t+f"{m}\n{bh}\n\n{path}"
        return t,hmac.new(s.c['access_secret'].encode(),msg.encode(),hashlib.sha256).hexdigest().upper()
    def auth(s):
        path="/v1.0/token?grant_type=1"; t,sig=s.sign("GET",path)
        r=json.load(urllib.request.urlopen(urllib.request.Request(f"https://openapi.tuya{s.c['region']}.com"+path,headers={"client_id":s.c['access_id'],"sign":sig,"t":t,"sign_method":"HMAC-SHA256"}),timeout=10))
        s.token=r['result']['access_token']; s.exp=time.time()+r['result']['expire_time']-60
    def cmd(s,cmds):
        if not s.token or time.time()>s.exp: s.auth()
        path=f"/v1.0/iot-03/devices/{s.c['device_id']}/commands"; body=json.dumps({"commands":cmds}); t,sig=s.sign("POST",path,body,s.token)
        req=urllib.request.Request(f"https://openapi.tuya{s.c['region']}.com"+path,data=body.encode(),method="POST",headers={"client_id":s.c['access_id'],"access_token":s.token,"sign":sig,"t":t,"sign_method":"HMAC-SHA256","Content-Type":"application/json"})
        return json.load(urllib.request.urlopen(req,timeout=10))
api=Tuya(cfg)
root=tk.Tk(); root.title("AleievPlay Лампа"); root.geometry("460x760"); root.configure(bg="#14161A"); root.resizable(False,False)
tk.Label(root,text="A L E I E V  •  ЛАМПА",bg="#14161A",fg="#F2E8D5",font=("Segoe UI",16,"bold")).pack(pady=10)
status=tk.Label(root,text="SSN: http://127.0.0.1:8765/blink",bg="#14161A",fg="#D98E4A",font=("Segoe UI",9)); status.pack()
def do(cmds,msg="Готово"):
    def run():
        try:
            cfg.update(action=action.get(),access_id=e_id.get().strip(),access_secret=e_sec.get().strip(),device_id=e_dev.get().strip(),bright=int(br.get()),temp=int(tp.get())); save(cfg); api.c=cfg
            r=api.cmd(cmds); root.after(0,lambda:status.config(text=msg+" ✓" if r.get('success') else str(r)[:120]))
        except Exception as ex: root.after(0,lambda:status.config(text="Ошибка: "+str(ex)[:120]))
    threading.Thread(target=run,daemon=True).start()
# color wheel
S=240; cv=tk.Canvas(root,width=S,height=S,bg="#14161A",highlightthickness=0); cv.pack(pady=6)
img=tk.PhotoImage(width=S,height=S)
for y in range(S):
    row=[]
    for x in range(S):
        dx,dy=x-S/2,y-S/2; d=math.hypot(dx,dy)/(S/2)
        if d>1: row.append("#14161A")
        else:
            h=(math.degrees(math.atan2(dy,dx))+360)%360; s=d
            c=h/60; i=int(c)%6; f=c-int(c); v=1; p=v*(1-s); q=v*(1-s*f); t=v*(1-s*(1-f))
            r,g,b=[(v,t,p),(q,v,p),(p,v,t),(p,q,v),(t,p,v),(v,p,q)][i]
            row.append("#%02x%02x%02x"%(int(r*255),int(g*255),int(b*255)))
    img.put("{"+" ".join(row)+"}",(0,y))
cv.create_image(0,0,anchor="nw",image=img); dot=cv.create_oval(S/2-7,S/2-7,S/2+7,S/2+7,outline="white",width=2)
last=[0]
def pick(e):
    dx,dy=e.x-S/2,e.y-S/2; d=min(1,math.hypot(dx,dy)/(S/2)); h=int((math.degrees(math.atan2(dy,dx))+360)%360)
    cv.coords(dot,e.x-7,e.y-7,e.x+7,e.y+7)
    if time.time()-last[0]>0.35:
        last[0]=time.time(); do([{"code":"work_mode","value":"colour"},{"code":"colour_data_v2","value":{"h":h,"s":int(d*1000),"v":int(br.get())}}],f"Цвет {h}°")
cv.bind("<B1-Motion>",pick); cv.bind("<Button-1>",pick)
def slider(label,frm,to,val):
    tk.Label(root,text=label,bg="#14161A",fg="#F2E8D5").pack()
    sc=tk.Scale(root,from_=frm,to=to,orient="horizontal",length=360,bg="#14161A",fg="#F2E8D5",highlightthickness=0); sc.set(val); sc.pack(); return sc
br=slider("Яркость",10,1000,cfg.get("bright",1000)); tp=slider("Температура: тёплый ← → холодный",0,1000,cfg.get("temp",350))
live=[0]
def live_white(*a):
    if time.time()-live[0]>0.4:
        live[0]=time.time(); do([{"code":"work_mode","value":"white"},{"code":"bright_value_v2","value":int(br.get())},{"code":"temp_value_v2","value":int(tp.get())}],"Белый")
br.config(command=live_white); tp.config(command=live_white)
row=tk.Frame(root,bg="#14161A"); row.pack(pady=8)
tk.Button(row,text="Белый свет",bg="#D98E4A",font=("Segoe UI",11,"bold"),command=lambda:do([{"code":"switch_led","value":True},{"code":"work_mode","value":"white"},{"code":"bright_value_v2","value":int(br.get())},{"code":"temp_value_v2","value":int(tp.get())}],"Белый")).pack(side="left",padx=4)
tk.Button(row,text="Мигнуть",bg="#2F5D50",fg="white",command=lambda:do([{"code":"work_mode","value":"colour"},{"code":"colour_data_v2","value":{"h":280,"s":1000,"v":1000}}],"Миг")).pack(side="left",padx=4)
tk.Button(row,text="Выкл",command=lambda:do([{"code":"switch_led","value":False}],"Выкл")).pack(side="left",padx=4)
tk.Label(root,text="За событие SSN лампа:",bg="#14161A",fg="#F2E8D5").pack(pady=(8,2))
action=tk.StringVar(value=cfg.get("action","Красная на 1 сек"))
tk.OptionMenu(root,action,"Красная на 1 сек","Цвет с круга на 1 сек","Выкл-вкл","Белый всполох").pack()
tk.Label(root,text="Ключи Tuya (один раз)",bg="#14161A",fg="#F2E8D5").pack(pady=(8,2))
def entry(k,show=""):
    e=tk.Entry(root,show=show,width=48); e.insert(0,cfg.get(k,"")); e.pack(pady=2); return e
e_id=entry("access_id"); e_sec=entry("access_secret","*"); e_dev=entry("device_id")
class H(BaseHTTPRequestHandler):
    def do_GET(s):
        u=urllib.parse.urlparse(s.path); q=urllib.parse.parse_qs(u.query)
        try:
            if u.path=='/blink':
                a=cfg.get('action','Красная на 1 сек')
                if a=='Выкл-вкл':
                    api.cmd([{"code":"switch_led","value":False}]); time.sleep(0.7); api.cmd([{"code":"switch_led","value":True}])
                elif a=='Белый всполох':
                    api.cmd([{"code":"work_mode","value":"white"},{"code":"bright_value_v2","value":1000}]); time.sleep(1)
                else:
                    api.cmd([{"code":"work_mode","value":"colour"},{"code":"colour_data_v2","value":{"h":0,"s":1000,"v":1000}}]); time.sleep(1)
                api.cmd([{"code":"work_mode","value":"white"},{"code":"bright_value_v2","value":int(br.get())},{"code":"temp_value_v2","value":int(tp.get())}])
            elif u.path=='/color': api.cmd([{"code":"work_mode","value":"colour"},{"code":"colour_data_v2","value":{"h":int(q.get('h',[280])[0]),"s":1000,"v":1000}}])
            elif u.path=='/white': api.cmd([{"code":"work_mode","value":"white"}])
        except Exception as e: print(e)
        s.send_response(200); s.end_headers(); s.wfile.write(b'ok')
    def log_message(s,*a): pass
threading.Thread(target=lambda:HTTPServer(('127.0.0.1',8765),H).serve_forever(),daemon=True).start()
root.mainloop()
