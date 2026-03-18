import sys
import json

import time
from digi.xbee.devices import XBeeDevice, RemoteXBeeDevice
from digi.xbee.models.address import XBee64BitAddress
from digi.xbee.io import IOLine, IOMode, IOValue
from digi.xbee.exception import XBeeException

# ── config mặc định ──────────────────────────────────
PORT     = "COM3"
BAUDRATE = 9600
# ────────────────────────────────────────────────────

device = None

def send(msg: dict):
    print(json.dumps(msg), flush=True)

def send_error(msg: str, mac: str = None):
    payload = {"type": "error", "message": msg}
    if mac:
        payload["mac"] = mac
    send(payload)

def send_status(msg: str):
    send({"type": "status", "message": msg})

def get_remote(mac: str) -> RemoteXBeeDevice:
    """Tìm remote device theo MAC address."""
    return RemoteXBeeDevice(device, XBee64BitAddress.from_hex_string(mac))

# ── IOLine helper ─────────────────────────────────────
IO_LINE_MAP = {
    "D0": IOLine.DIO0_AD0,  "D1": IOLine.DIO1_AD1,
    "D2": IOLine.DIO2_AD2,  "D3": IOLine.DIO3_AD3,
    "D4": IOLine.DIO4_AD4,  "D5": IOLine.DIO5_AD5,
    "D6": IOLine.DIO6,      "D7": IOLine.DIO7,
    "D8": IOLine.DIO8,
}

IO_MODE_MAP = {
    "disabled"      : IOMode.DISABLED,
    "digital_in"    : IOMode.DIGITAL_IN,
    "digital_out_low" : IOMode.DIGITAL_OUT_LOW,
    "digital_out_high": IOMode.DIGITAL_OUT_HIGH,
    "adc"           : IOMode.ADC,
}

def parse_io_line(name: str) -> IOLine:
    name = name.upper()
    if name not in IO_LINE_MAP:
        raise ValueError(f"Unknown IO line: {name}. Valid: {list(IO_LINE_MAP.keys())}")
    return IO_LINE_MAP[name]

def parse_io_mode(mode: str) -> IOMode:
    mode = mode.lower()
    if mode not in IO_MODE_MAP:
        raise ValueError(f"Unknown IO mode: {mode}. Valid: {list(IO_MODE_MAP.keys())}")
    return IO_MODE_MAP[mode]

# ── commands ──────────────────────────────────────────

def open_device():
    global device
    try:
        device = XBeeDevice(PORT, BAUDRATE)
        device.open()
        send_status(f"Opened {PORT} @ {BAUDRATE}")
    except XBeeException as e:
        send_error(f"Cannot open device: {e}")

def close_device():
    global device
    if device and device.is_open():
        device.close()
        send_status("Device closed")

def set_config(args: dict):
    global PORT, BAUDRATE
    if "port"     in args: PORT     = args["port"]
    if "baudrate" in args: BAUDRATE = int(args["baudrate"])
    send_status(f"Config set: port={PORT} baudrate={BAUDRATE}")

def discover_network():
    if device is None or not device.is_open():
        send_error("Device not open")
        return
    try:
        network = device.get_network()


        network.set_discovery_timeout(15)

        network.clear()

        def on_node_discovered(node):
            send({
                "type"    : "node",
                "addr64"  : str(node.get_64bit_addr()),
                "addr16"  : str(node.get_16bit_addr()),
                "node_id" : node.get_node_id(),
            })

        network.add_device_discovered_callback(on_node_discovered)
        send_status("Discovery started...")
        network.start_discovery_process()

        while network.is_discovery_running():
            time.sleep(0.5)
            pass

        network.del_device_discovered_callback(on_node_discovered)
        send({"type": "discovery_done", "total": len(network.get_devices())})

    except XBeeException as e:
        send_error(f"Discovery failed: {e}")

def set_remote_io(args: dict):
    mac = args.get("mac", "unknown")
    try:
        line   = parse_io_line(args["line"])
        mode   = parse_io_mode(args["mode"])
        remote = get_remote(mac)

        remote.set_io_configuration(line, mode)

        send({
            "type"  : "set_io_done",
            "mac"   : mac,
            "line"  : args["line"],
            "mode"  : args["mode"],
        })

    except KeyError as e:
        send_error(f"Missing field: {e}", mac)
    except ValueError as e:
        send_error(str(e), mac)
    except XBeeException as e:
        send_error(f"set_remote_io failed: {e}", mac)  # ← biết device nào lỗi

    except KeyError as e:
        send_error(f"Missing field: {e}")
    except ValueError as e:
        send_error(str(e))
    except XBeeException as e:
        send_error(f"set_remote_io failed: {e}")

def get_remote_io(args: dict):
    mac = args.get("mac", "unknown")
    try:
        line   = parse_io_line(args["line"])
        remote = get_remote(mac)
        sample = remote.read_io_sample()

        result = {
            "type" : "io_value",
            "mac"  : mac,
            "line" : args["line"],
        }

        if sample.has_digital_value(line):
            result["kind"]  = "digital"
            result["value"] = 1 if sample.get_digital_value(line) == IOValue.HIGH else 0
        elif sample.has_analog_value(line):
            result["kind"]  = "analog"
            result["value"] = sample.get_analog_value(line)
        else:
            result["kind"]  = "unknown"
            result["value"] = None

        send(result)

    except KeyError as e:
        send_error(f"Missing field: {e}", mac)
    except ValueError as e:
        send_error(str(e), mac)
    except XBeeException as e:
        send_error(f"get_remote_io failed: {e}", mac)  # ← biết device nào lỗi

# ── main loop ────────────────────────────────────────
while True:
    line = sys.stdin.readline()
    if not line:
        break

    line = line.strip()
    if not line:
        continue

    try:
        packet = json.loads(line)
    except json.JSONDecodeError:
        send_error(f"Invalid JSON: {line}")
        continue

    cmd  = packet.get("cmd",  "")
    args = packet.get("args", {})

    if   cmd == "set_config"   : set_config(args)
    elif cmd == "open"         : open_device()
    elif cmd == "discover"     : discover_network()
    elif cmd == "set_remote_io": set_remote_io(args)
    elif cmd == "get_remote_io": get_remote_io(args)
    elif cmd == "close"        : close_device()
    elif cmd == "quit"         : close_device(); send_status("bye"); break
    else                       : send_error(f"Unknown command: {cmd}")