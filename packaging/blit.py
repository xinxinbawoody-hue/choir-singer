import ctypes,struct,time,sys,os
sys.path.insert(0,os.getcwd())
import numpy as np, tkinter as tk, skia
from PIL import Image,ImageTk
from choir_singer import system
r=tk.Tk(); r.geometry("1880x960+0+0"); c=tk.Canvas(r,highlightthickness=0); c.pack(fill="both",expand=True); r.update()
W,H=c.winfo_width(),c.winfo_height(); print(W,H,r.winfo_screenwidth(),os.cpu_count())
px=np.random.default_rng(0).integers(0,255,(H,W,4),np.uint8).astype(np.uint8)
im=Image.frombuffer("RGB",(W,H),px,"raw","RGBX",0,1)
def tm(n,f,k=15):
    x=[]
    for _ in range(k): t=time.perf_counter(); f(); x.append(time.perf_counter()-t)
    print(f"RES {n}: {sorted(x)[k//2]*1000:.1f} ms",flush=True)
ph=ImageTk.PhotoImage(im); c.create_image(0,0,image=ph,anchor="nw"); r.update()
tm("tk paste",lambda:ph.paste(im)); 
def both(): ph.paste(im); r.update_idletasks()
tm("tk paste+draw",both)
tm("masks",lambda:system.put_pixels(c,px))
u,g=ctypes.WinDLL("user32"),ctypes.WinDLL("gdi32"); P=ctypes.c_void_p;I=ctypes.c_int;U=ctypes.c_uint
u.GetDC.restype=P;u.GetDC.argtypes=[P];u.ReleaseDC.argtypes=[P,P]
g.SetDIBitsToDevice.argtypes=[P,I,I,U,U,I,I,U,U,P,P,U]
g.StretchDIBits.argtypes=[P]+[I]*8+[P,P,U,U]
def bgr(w=W,h=H):
    d=u.GetDC(c.winfo_id()); g.SetDIBitsToDevice(d,0,0,w,h,0,0,0,h,px.ctypes.data,struct.pack("<IiiHHIIiiII",40,w,-h,1,32,0,0,0,0,0,0),0); g.GdiFlush(); u.ReleaseDC(c.winfo_id(),d)
tm("bgr",bgr)
def half():
    d=u.GetDC(c.winfo_id()); g.StretchDIBits(d,0,0,W,H,0,0,W//2,H//2,px.ctypes.data,struct.pack("<IiiHHIIiiII",40,W//2,-(H//2),1,32,0,0,0,0,0,0),0,0xCC0020); g.GdiFlush(); u.ReleaseDC(c.winfo_id(),d)
tm("half stretched",half)
g.CreateCompatibleDC.restype=P;g.CreateCompatibleDC.argtypes=[P];g.CreateDIBSection.restype=P;g.CreateDIBSection.argtypes=[P,P,U,P,P,U];g.SelectObject.argtypes=[P,P];g.BitBlt.argtypes=[P,I,I,I,I,P,I,I,U]
bits=P(); m=g.CreateCompatibleDC(None); b=g.CreateDIBSection(None,struct.pack("<IiiHHIIiiII",40,W,-H,1,32,0,0,0,0,0,0),0,ctypes.byref(bits),None,0); g.SelectObject(m,b)
def blt():
    d=u.GetDC(c.winfo_id()); g.BitBlt(d,0,0,W,H,m,0,0,0xCC0020); g.GdiFlush(); u.ReleaseDC(c.winfo_id(),d)
tm("bitblt section",blt)
