"""Wayland fixed-position mouse worker. The desktop authorizes the session."""
import asyncio
import json
import sys
from uuid import uuid4


async def run():
    from dbus_next import Message, MessageType, Variant
    from dbus_next.aio import MessageBus

    bus = await MessageBus().connect()
    dest = "org.freedesktop.portal.Desktop"
    path = "/org/freedesktop/portal/desktop"
    remote = "org.freedesktop.portal.RemoteDesktop"
    pending = {}

    def response(msg):
        if msg.interface == "org.freedesktop.portal.Request" and msg.member == "Response":
            future = pending.get(msg.path)
            if future and not future.done():
                future.set_result(msg.body)

    bus.add_message_handler(response)

    async def call(interface, member, signature, body):
        reply = await bus.call(Message(destination=dest, path=path, interface=interface,
                                       member=member, signature=signature, body=body))
        if reply.message_type == MessageType.ERROR:
            raise RuntimeError(str(reply.body[0]) if reply.body else reply.error_name)
        return reply.body

    async def request(interface, member, signature, args, options):
        token = "pd" + uuid4().hex
        sender = bus.unique_name[1:].replace(".", "_")
        handle = f"{path}/request/{sender}/{token}"
        pending[handle] = asyncio.get_running_loop().create_future()
        options["handle_token"] = Variant("s", token)
        await call(interface, member, signature, [*args, options])
        code, result = await pending[handle]
        del pending[handle]
        if code:
            raise RuntimeError("A seleção da tela foi cancelada ou recusada.")
        return result

    await bus.call(Message(destination="org.freedesktop.DBus", path="/org/freedesktop/DBus",
                           interface="org.freedesktop.DBus", member="AddMatch", signature="s",
                           body=["type='signal',interface='org.freedesktop.portal.Request',member='Response'"]))
    session = (await request(remote, "CreateSession", "a{sv}", [], {
        "session_handle_token": Variant("s", "pd" + uuid4().hex)
    }))["session_handle"].value
    await request(remote, "SelectDevices", "oa{sv}", [session], {"types": Variant("u", 2)})
    await request("org.freedesktop.portal.ScreenCast", "SelectSources", "oa{sv}", [session],
                  {"types": Variant("u", 1), "multiple": Variant("b", False)})
    result = await request(remote, "Start", "osa{sv}", [session, ""], {})
    stream, props = result["streams"].value[0]
    if "size" not in props or not result["devices"].value & 2:
        raise RuntimeError("O sistema não liberou o monitor e o ponteiro.")
    width, height = props["size"].value
    print("ready", flush=True)
    for line in sys.stdin:
        x, y, button = json.loads(line)
        await call(remote, "NotifyPointerMotionAbsolute", "oa{sv}udd",
                   [session, {}, stream, x * width, y * height])
        for state in (1, 0):
            await call(remote, "NotifyPointerButton", "oa{sv}iu",
                       [session, {}, (272, 273, 274)[button], state])
        print("clicked", flush=True)


def main():
    try:
        asyncio.run(run())
    except Exception as error:
        print(f"Falha no controle do ponteiro: {error}", flush=True)
        return 1
    return 0
