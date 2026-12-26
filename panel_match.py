"""Bind sibling devices by Windows PnP ancestry. Never export names or identifiers."""
import ctypes as ct
from ctypes import wintypes as wt
import uuid

DISPLAY_PREFIX = 'USB\\VID_345F&PID_9132\\'
TOUCH_PREFIX = 'USB\\VID_374A&PID_A401\\'


class Ambiguous(ValueError):
    pass


class PropertyKey(ct.Structure):
    _fields_ = [('fmtid',ct.c_ubyte*16),('pid',wt.DWORD)]


class Parents:
    def __init__(self):
        self.cm=ct.WinDLL('cfgmgr32.dll')

    def locate(self, name):
        node=wt.DWORD()
        if self.cm.CM_Locate_DevNodeW(ct.byref(node),ct.c_wchar_p(name),0):
            raise Ambiguous
        return node.value

    def parent(self, node):
        parent=wt.DWORD()
        if self.cm.CM_Get_Parent(ct.byref(parent),node,0):
            raise Ambiguous
        return parent.value

    def interface(self, path):
        # DEVPKEY_Device_InstanceId for a HID interface symbolic link.
        key=PropertyKey((ct.c_ubyte*16).from_buffer_copy(
            uuid.UUID('78c34fc8-104a-4aca-9ea4-524d52996e57').bytes_le),256)
        value=ct.create_unicode_buffer(512)
        length=wt.DWORD(ct.sizeof(value))
        typ=wt.DWORD()
        if self.cm.CM_Get_Device_Interface_PropertyW(ct.c_wchar_p(path.decode('utf8')),
                ct.byref(key),ct.byref(typ),value,ct.byref(length),0) or typ.value!=18:
            raise Ambiguous
        return self.locate(value.value)


def select_siblings(nodes, api):
    """A single unambiguous hub with one display and one matching digitizer."""
    def group(prefix):
        return [(name,api.locate(name)) for name in nodes if name.startswith(prefix)]
    panels=group(DISPLAY_PREFIX)
    touches=group(TOUCH_PREFIX)
    pairs=[(d,t) for d in panels for t in touches if api.parent(d[1])==api.parent(t[1])]
    if len(pairs)!=1:
        raise Ambiguous
    return pairs[0]


def hid_rows(rows, target, api):
    selected=[]
    for row in rows:
        path=row.get('path')
        if not isinstance(path,bytes) or not path:
            continue
        node=api.interface(path)
        for depth in range(3):
            if node==target:
                selected.append(row)
                break
            if depth<2:
                node=api.parent(node)
    return selected


def paired_devices(nodes, displays, controls, touches):
    api=Parents()
    (panel,pid),(_,tid)=select_siblings(nodes,api)
    # The libusb0 address is not a Windows connector number. Match the
    # standard USB serial descriptor to the physical devnode, never by order.
    if sum(n.startswith(DISPLAY_PREFIX) for n in nodes)>1:
        serial=panel[len(DISPLAY_PREFIX):]
        if not serial or '&' in serial:
            raise Ambiguous
        expected={n[len(DISPLAY_PREFIX):] for n in nodes if n.startswith(DISPLAY_PREFIX)}
        devices={(d.serial_number or '').upper():d for d in displays}
        if len(devices)!=len(displays) or not all(devices) or devices.keys()!=expected:
            raise Ambiguous
        candidates=[devices[serial]]
    elif len(displays)==1:
        candidates=displays
    else:
        raise Ambiguous
    return candidates[0],hid_rows(controls,pid,api),hid_rows(touches,tid,api)


def panel_prefix(control,stop):
    """Fixed manufacturer model header only. Never return, persist or log serial data."""
    data=bytearray()
    for offset in (0xe0,0xe8,0xf0):
        if stop.is_set():
            return False
        request=bytes((0,0xf5,0,0x1f,offset,0,0,0,0))
        if control.send_feature_report(request)!=9:
            return False
        response=control.get_feature_report(0,9)
        if len(response)!=9 or response[0]!=0:
            return False
        data.extend(response[1:])
    return (data[:2]==b'\x5a\xa5' and 17<=data[2]<=30
            and data[3:19]==b'MCVKC030360*0960')
