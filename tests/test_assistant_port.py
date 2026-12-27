"""MCP start when Windows has reserved the saved port (WSAEACCES, WinError 10013)."""
import json,socket,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
from kinetic_cut import assistant
from kinetic_cut.assistant import AssistantConnection,port_reserved


def reserved():
    error=OSError(13,'An attempt was made to access a socket in a way forbidden by its access permissions'); error.winerror=10013
    return error


def in_use():
    error=OSError(98,'Only one usage of each socket address is normally permitted'); error.winerror=10048
    return error


class Server:
    """Stand-in for MCPServer: refuses the ports in `refused` with the given error."""
    refused={}; opened=[]
    def __init__(self,dispatch,tools,token,port=48765):
        if port in Server.refused:raise Server.refused[port]
        self.port=port or 50123; Server.opened.append(self.port); self.closed=False
    def close(self):self.closed=True


class ReservedPortTests(unittest.TestCase):
    def setUp(self):
        self.home=tempfile.TemporaryDirectory(); self.file=Path(self.home.name)/'assistant-connection.json'
        Server.refused={}; Server.opened=[]
        self.patches=[patch.object(assistant,'MCPServer',Server),patch.object(assistant,'connection_file',lambda:self.file)]
        for item in self.patches:item.start()
        self.c=types.SimpleNamespace(server=None,config=dict(token='t'*40,port=65127),error='',notes=[],dispatch=None,client_seen=lambda name:None)
        self.c.note=self.c.notes.append
        self.c.fallback_server=types.MethodType(AssistantConnection.fallback_server,self.c)
    def tearDown(self):
        for item in self.patches:item.stop()
        self.home.cleanup()
    def start(self):AssistantConnection.start(self.c)

    def test_free_saved_port_is_kept(self):
        self.start()
        self.assertEqual(self.c.server.port,65127); self.assertEqual(self.c.error,''); self.assertEqual(len(self.c.notes),1)
        self.assertEqual(json.loads(self.file.read_text(encoding='utf-8'))['port'],65127)

    def test_reserved_saved_port_moves_to_default_and_is_saved_for_the_bridge(self):
        Server.refused={65127:reserved()}
        self.start()
        self.assertEqual(self.c.server.port,48765); self.assertEqual(self.c.error,'')
        self.assertEqual(json.loads(self.file.read_text(encoding='utf-8'))['port'],48765)
        self.assertIn('reserved port 65127',self.c.notes[0]); self.assertIn('48765',self.c.notes[0])

    def test_reserved_default_tries_neighbours_then_any_free_port(self):
        self.c.config['port']=48765
        Server.refused={port:reserved() for port in range(48765,48775)}
        self.start()
        self.assertEqual(self.c.server.port,50123); self.assertEqual(self.c.error,'')

    def test_port_used_by_another_program_is_not_moved(self):
        Server.refused={65127:in_use()}
        self.start()
        self.assertIsNone(self.c.server); self.assertEqual(Server.opened,[])
        self.assertIn('second Kinetic Cut',self.c.error); self.assertEqual(self.c.config['port'],65127); self.assertFalse(self.file.exists())

    def test_nothing_available_reports_the_reservation(self):
        Server.refused={port:reserved() for port in [65127,0,*range(48765,48775)]}
        self.start()
        self.assertIsNone(self.c.server); self.assertIn('Windows has reserved',self.c.error); self.assertFalse(self.file.exists())

    def test_real_socket_errors_are_classified(self):
        self.assertTrue(port_reserved(reserved())); self.assertFalse(port_reserved(in_use()))
        with socket.socket() as first, socket.socket() as second:
            first.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1); first.bind(('127.0.0.1',0)); first.listen()
            with self.assertRaises(OSError) as raised:second.bind(first.getsockname())
        self.assertFalse(port_reserved(raised.exception))


if __name__=='__main__':unittest.main()
