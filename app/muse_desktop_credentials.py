"""Windows current-user DPAPI credential storage. No cleartext token on disk."""
import ctypes
import json
import os
import uuid
from ctypes import wintypes
from pathlib import Path

class Blob(ctypes.Structure):
    _fields_=[("cbData",wintypes.DWORD),("pbData",ctypes.POINTER(ctypes.c_ubyte))]

def crypt(value, decrypt=False):
    if os.name!="nt":raise RuntimeError("Windows DPAPI unavailable")
    if not isinstance(value,bytes) or not value:raise ValueError("Empty DPAPI input")
    buf=(ctypes.c_ubyte*len(value)).from_buffer_copy(value)
    src=Blob(len(value),ctypes.cast(buf,ctypes.POINTER(ctypes.c_ubyte)));out=Blob()
    dll=ctypes.WinDLL("crypt32",use_last_error=True)
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    kernel.LocalFree.argtypes=[ctypes.c_void_p];kernel.LocalFree.restype=ctypes.c_void_p
    if decrypt:
        fn=dll.CryptUnprotectData
        fn.argtypes=[ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,wintypes.DWORD,ctypes.POINTER(Blob)]
    else:
        fn=dll.CryptProtectData
        fn.argtypes=[ctypes.POINTER(Blob),wintypes.LPCWSTR,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,wintypes.DWORD,ctypes.POINTER(Blob)]
    fn.restype=wintypes.BOOL
    try:
        if not fn(ctypes.byref(src),None,None,None,None,1,ctypes.byref(out)):
            raise RuntimeError("Windows DPAPI failed")
        return ctypes.string_at(out.pbData,out.cbData)
    finally:
        ctypes.memset(buf,0,len(value))
        if out.pbData:
            ctypes.memset(out.pbData,0,out.cbData)
            kernel.LocalFree(ctypes.cast(out.pbData,ctypes.c_void_p))

class Store:
    def __init__(self,folder):
        self.folder=Path(folder)
        self.path=self.folder/"muse-client.dpapi"
    def read(self):
        if not self.path.exists():return None
        raw=self.path.read_bytes()
        if not 0<len(raw)<=65536:raise ValueError("Invalid encrypted settings")
        return json.loads(crypt(raw,True).decode("utf-8"))
    def save(self,base,token):
        self.folder.mkdir(parents=True,exist_ok=True)
        payload=crypt(json.dumps({"base":base,"token":token}).encode("utf-8"))
        temp=self.folder/("muse-"+uuid.uuid4().hex+".tmp")
        try:
            with temp.open("xb") as f:
                f.write(payload);f.flush();os.fsync(f.fileno())
            os.replace(temp,self.path)
        finally:temp.unlink(missing_ok=True)
    def clear(self):
        self.path.unlink(missing_ok=True)
