"""Read-only OTA metadata, with explicit field allowlisting."""
import re

COMMANDS = ("getMvRemoteUpdateDeviceOtaInfo", "getMvRemoteUpdateStatus")
TOKEN = re.compile(r"[A-Za-z0-9._-]{1,100}\Z")


def token(value):
    return value if isinstance(value, str) and TOKEN.fullmatch(value) else None


def summarize(device, info, status):
    data = info.get("data") if info.get("outcome") == "json" else None
    data = data if isinstance(data, dict) else {}
    images = data.get("imgList")
    images = images if isinstance(images, list) else []
    raw = status.get("data")
    code = str(raw) if type(raw) in (str,int) and re.fullmatch(r"[0-9]{1,4}", str(raw)) else None
    return {"model":token(device.get("model")), "reported_firmware":token(device.get("firmware")),
            "ota_firmware":token(data.get("fwVersion")), "ota_schema_version":token(data.get("version")),
            "images":[{"name":token(i.get("imgName")), "version":token(i.get("imgVersion"))}
                      for i in images[:32] if isinstance(i,dict)],
            "info_outcome":info.get("outcome"),"status_outcome":status.get("outcome"),
            "status_code":code,"status_note":"Raw observed status; meaning not guaranteed.",
            "writes_sent":0}
