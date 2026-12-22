import gzip
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from unittest import TestCase
import uuid
from server_world import migrate, offline_uuid, properties, read, write


class ServerWorldTests(TestCase):
    def test_offline_uuid_matches_java(self):
        # A well known value: every offline server gives Notch this ID.
        self.assertEqual(str(offline_uuid("Notch")),"b50ad385-829d-3141-a216-7e7d7539ba7f")

    def test_owner_becomes_the_bot(self):
        old=uuid.UUID("11111111-2222-4333-8444-555555555555")
        owner={b"UUID":(11,struct.unpack(">4i",old.bytes)),b"Pos":(9,(6,[1.5,64.0,-2.5])),b"Air":(2,300),b"Big":(4,-5),
               b"Inventory":(9,(10,[{b"id":(8,b"minecraft:stick"),b"Count":(1,3),b"Slot":(1,0)}])),b"Empty":(9,(0,[])),
               b"Bytes":(7,(1,-1)),b"Longs":(12,(2**40,))}
        data={b"Data":(10,{b"Player":(10,owner),b"LevelName":(8,b"Auto Player Test"),b"Difficulty":(1,3)})}
        with TemporaryDirectory() as folder:
            world=Path(folder)
            (world/"level.dat").write_bytes(gzip.compress(write(b"",data)))
            (world/"ftbquests").mkdir()
            (world/"ftbquests"/f"{old}.snbt").write_text(f'{{ uuid: "{old}" }}')
            self.assertEqual(migrate(world,"AutoPlayer"),"hard")
            new=offline_uuid("AutoPlayer")
            _,player=read(gzip.decompress((world/"playerdata"/f"{new}.dat").read_bytes()))
            self.assertEqual(player.pop(b"UUID"),(11,struct.unpack(">4i",new.bytes)))
            self.assertEqual(player,{k:v for k,v in owner.items() if k!=b"UUID"})
            _,level=read(gzip.decompress((world/"level.dat").read_bytes()))
            self.assertNotIn(b"Player",level[b"Data"][1])
            self.assertEqual([p.name for p in (world/"ftbquests").iterdir()],[f"{new}.snbt"])
            self.assertIn(str(new),(world/"ftbquests"/f"{new}.snbt").read_text())

    def test_server_stays_on_this_pc(self):
        text=properties("Auto Player Test",25566,"normal")
        self.assertIn("server-ip=127.0.0.1\n",text)
        self.assertIn("enable-rcon=false\n",text)
