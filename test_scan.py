from pathlib import Path
import gzip
import json
import struct
import tempfile
import unittest
import zipfile
import zlib

from office import Office
import scan

WORLD,OVER="Made up","minecraft:overworld"
PNG=b"\x89PNG\r\n\x1a\nnot really"


class Longs(list): pass
class Ints(list): pass
class Byte(int): pass
class Short(int): pass


def tag(v):
    """Kind and bytes of a value, the other way round than scan.nbt."""
    if isinstance(v,Byte): return 1,struct.pack(">b",v)
    if isinstance(v,Short): return 2,struct.pack(">h",v)
    if isinstance(v,int): return 3,struct.pack(">i",v)
    if isinstance(v,bytes): return 7,struct.pack(">i",len(v))+v
    if isinstance(v,str): return 8,struct.pack(">H",len(v.encode()))+v.encode()
    if isinstance(v,Ints): return 11,struct.pack(f">i{len(v)}i",len(v),*v)
    if isinstance(v,Longs): return 12,struct.pack(f">i{len(v)}q",len(v),*v)
    if isinstance(v,list): return 9,bytes([tag(v[0])[0] if v else 0])+struct.pack(">i",len(v))+b"".join(tag(w)[1] for w in v)
    out=b""
    for k,w in v.items(): kind,body=tag(w); out+=bytes([kind])+tag(k)[1]+body
    return 10,out+b"\0"

def file(v): return b"\x0a\0\0"+tag(v)[1]

def region(path,chunks,when=1):
    """A region file with these chunks: {(cx,cz): tags}."""
    where,times,body=bytearray(4096),bytearray(4096),b""
    for (cx,cz),v in chunks.items():
        data=zlib.compress(file(v)); data=struct.pack(">IB",len(data)+1,2)+data; data+=bytes(-len(data)%4096)
        i=4*((cx&31)+32*(cz&31)); where[i:i+4]=struct.pack(">I",(2+len(body)//4096)<<8|len(data)//4096); times[i:i+4]=struct.pack(">I",when); body+=data
    path.parent.mkdir(parents=True,exist_ok=True); path.write_bytes(where+times+body)

def cells(blocks,ground=5):
    """Section 4: stone below the ground, the given blocks by place, else air."""
    return [blocks.get((i&15,64+(i>>8),i>>4&15),"stone" if i>>8<ground else "air") for i in range(4096)]

def modern(cx,cz,blocks={},entities=()):
    names=cells(blocks); palette=sorted(set(names)); bits=max(4,(len(palette)-1).bit_length()); per=64//bits; data=Longs()
    for i in range(0,4096,per):
        n=sum(palette.index(b)<<bits*k for k,b in enumerate(names[i:i+per])); data.append(n-(1<<64) if n>>63 else n)
    def entry(b): name,_,facing=b.partition("|"); return {"Name":name if ":" in name else "minecraft:"+name,**({"Properties":{"facing":facing}} if facing else {})}
    return {"DataVersion":3465,"yPos":-4,"xPos":cx,"zPos":cz,"sections":[{"Y":Byte(4),"block_states":{"palette":[entry(b) for b in palette],"data":data}}],"block_entities":[dict(e) for e in entities]}

def legacy(blocks={},entities=(),wide=None,ids=dict(air=0,stone=1,machine=2500)):
    numbers=[ids[b] for b in cells(blocks)]
    s={"Y":Byte(4),"Data":bytes(2048)}
    if wide: s.update(Blocks16=struct.pack(wide+"4096H",*numbers),Data16=struct.pack(wide+"4096H",*[7 if n>1 else 0 for n in numbers]))
    else: s.update(Blocks=bytes(n&255 for n in numbers),Add=bytes((numbers[i]>>8)|(numbers[i+1]>>8)<<4 for i in range(0,4096,2)))
    return {"Level":{"Sections":[s],"TileEntities":[dict(e) for e in entities],"HeightMap":Ints([69]*256)}}


class ScanTest(unittest.TestCase):
    def setUp(self):
        self.place=tempfile.TemporaryDirectory(); self.addCleanup(self.place.cleanup); self.home=Path(self.place.name)
        jar=self.home/"mod.jar"
        cube=lambda t: json.dumps({"parent":"block/cube_all","textures":{"all":t}})
        files={"minecraft/models/block/cube_all.json":json.dumps({"elements":[{"from":[0,0,0],"to":[16,16,16],"faces":{s:{"texture":"#all"} for s in scan.SIDES}}]}),
            "minecraft/blockstates/stone.json":'{"variants":{"":{"model":"block/stone"}}}',"minecraft/models/block/stone.json":cube("block/stone"),
            "m/blockstates/box.json":'{"variants":{"facing=north":{"model":"m:block/box"},"facing=east":{"model":"m:block/box","y":90}}}',
            "m/models/block/box.json":json.dumps({"parent":"block/cube_all","textures":{"all":"m:block/side","front":"m:block/front"},"elements":[{"from":[0,0,0],"to":[16,16,16],"faces":{s:{"texture":"#front" if s=="north" else "#all"} for s in scan.SIDES}}]})}
        with zipfile.ZipFile(jar,"w") as z:
            for name,text in files.items(): z.writestr("assets/"+name,text)
            for t in("minecraft/textures/block/stone","m/textures/block/side","m/textures/block/front","m/textures/block/lonely_side","m/textures/gui/panel"): z.writestr(f"assets/{t}.png",PNG)
            z.writestr("assets/m/textures/block/fake.png","text"); z.writestr("secret.png",PNG)
        self.assets=scan.Assets([jar],self.home/"textures"); self.scanner=scan.Scanner(self.home,self.assets)
        self.root=self.home/"server"/WORLD; self.root.mkdir(parents=True); (self.root/"level.dat").write_bytes(gzip.compress(file({"Data":{}})))
        self.office=Office(":memory:"); self.office.add_chunk(WORLD,OVER,0,0,"You")

    def save(self,chunks,when=1): region(self.root/"region"/"r.0.0.mca",chunks,when)
    def look(self,cx=0,cz=0): return self.scanner.chunk_payload(self.office,WORLD,OVER,cx,cz)
    def seen(self,p): return {(p["blocks"][i]&15,p["y"]+(p["blocks"][i]>>8),p["blocks"][i]>>4&15):(p["palette"][p["blocks"][i+1]],p["blocks"][i+2]) for i in range(0,len(p["blocks"]),3)}

    def test_hidden_blocks_are_dropped(self):
        self.save({(0,0):modern(0,0)}); p=self.look(); seen=self.seen(p)
        self.assertNotIn((5,66,5),seen); self.assertEqual(seen[5,68,5][1],2); self.assertEqual(seen[0,66,5][1],16)
        self.assertEqual(sum(p["buried"][1::3])+len(seen),5*256); json.dumps(p)

    def test_a_neighbour_in_the_base_hides_the_edge(self):
        self.save({(0,0):modern(0,0),(1,0):modern(1,0)}); alone=self.look(); self.assertIn((15,66,5),self.seen(alone))
        self.office.add_chunk(WORLD,OVER,1,0,"You"); both=self.look(); self.assertNotIn((15,66,5),self.seen(both)); self.assertNotEqual(alone["version"],both["version"])

    def test_only_the_base(self):
        self.save({(0,0):modern(0,0),(1,0):modern(1,0)})
        self.assertIsNone(self.look(1,0)); self.assertNotIn((WORLD,OVER,1,0),self.scanner.chunks)
        self.assertIsNone(self.scanner.chunk_payload(self.office,WORLD,"minecraft:the_nether",0,0))

    def test_facing_turns_the_front(self):
        self.save({(0,0):modern(0,0,{(3,69,3):"m:box|north",(6,69,3):"m:box|east"})}); seen=self.seen(self.look())
        self.assertEqual(seen[3,69,3][0]["textures"]["north"],"m:block/front"); self.assertEqual(seen[6,69,3][0]["textures"]["east"],"m:block/front")

    def test_unknown_blocks_get_a_name_match_or_a_steady_colour(self):
        self.save({(0,0):modern(0,0,{(3,69,3):"m:lonely",(6,69,3):"other:thing"})}); seen=self.seen(self.look())
        self.assertEqual(seen[3,69,3][0]["textures"]["top"],"m:block/lonely_side"); self.assertEqual(seen[6,69,3][0]["guess"],1); self.assertEqual(seen[6,69,3][0]["quads"][0][:2],[-1,scan.hashed("other:thing")])

    def test_pipes_carry_their_connections(self):
        self.save({(0,0):modern(0,0,{(3,69,3):"gtceu:tin_double_cable"},[{"id":"gtceu:cable","x":3,"y":69,"z":3,"connections":0b110000}])})
        block=self.seen(self.look())[3,69,3][0]; self.assertEqual((block["shape"],block["connections"]),("cable",["west","east"])); self.assertNotIn("full",block)

    def test_same_time_means_no_reading(self):
        self.save({(0,0):modern(0,0)}); first=self.look(); self.assertIs(self.look(),first)
        self.save({(0,0):modern(0,0,{(3,69,3):"m:box|north"})},2); self.assertNotEqual(self.look()["version"],first["version"])

    def test_a_chunk_in_the_middle_of_writing_keeps_the_last_good_one(self):
        self.save({(0,0):modern(0,0)}); first=self.look()
        path=self.root/"region"/"r.0.0.mca"; data=bytearray(path.read_bytes()); data[8197:8260]=bytes(63); data[4096:4100]=struct.pack(">I",9); path.write_bytes(data)
        self.assertEqual(self.look()["version"],first["version"]); self.assertEqual(self.scanner.chunk(WORLD,OVER,0,0)[0],1)

    def test_missing_chunk_is_empty(self): self.assertEqual(self.look()["blocks"],[])

    def old_world(self,chunk):
        (self.root/"level.dat").write_bytes(gzip.compress(file({"Data":{},"FML":{"ItemData":[{"K":"\x01minecraft:stone","V":1},{"K":"\x02minecraft:stick","V":280},{"K":"\x01gregtech:gt.blockmachines","V":2500}]}})))
        self.save({(0,0):chunk})

    def test_legacy_ids_and_machine_kinds(self):
        machine={"id":"BaseMetaTileEntity","x":3,"y":69,"z":3,"mID":301,"mFacing":Short(5)}; pipe={"id":"BaseMetaPipeEntity","x":5,"y":69,"z":3,"mID":1246,"mConnections":Byte(3)}
        for wide in(None,">","<"):
            with self.subTest(wide):
                self.scanner=scan.Scanner(self.home,self.assets)
                self.old_world(legacy({(3,69,3):"machine",(5,69,3):"machine"},[machine,pipe],wide)); p=self.look(); seen=self.seen(p)
                block=seen[3,69,3][0]; self.assertEqual((block["name"],block["mID"],block["facing"]),("gregtech:gt.blockmachines",301,"east"))
                self.assertEqual(seen[5,69,3][0]["connections"],["down","up"]); self.assertEqual(seen[5,68,5][0]["name"],"minecraft:stone"); self.assertNotIn((5,66,5),seen)
                self.assertEqual(p["info"][str(3+3*16+(69-p["y"])*256)]["mID"],301)

    def test_block_names_of_1_12(self): self.assertEqual(scan.block_names({"FML":{"Registries":{"minecraft:blocks":{"ids":[{"K":"minecraft:dirt","V":3}]}}}}),{3:"minecraft:dirt"})

    def test_texture_paths(self):
        self.assertEqual(self.assets.texture("m","block/side"),PNG); self.assertEqual(self.assets.texture("m","block/side.png"),PNG); self.assertEqual(self.assets.texture("m","block/side"),PNG)
        for ns,path in(("m","../../../secret"),("..","secret"),("m","block/../block/side"),("m","/block/side"),("m","block//side"),("m","C:/secret"),("m","block\\side"),("m","block/fake"),("m","block/missing"),("m/x","side"),("","block/side"),("m","")):
            with self.subTest(path): self.assertIsNone(self.assets.texture(ns,path))

    def test_world_names_stay_in_their_folder(self):
        self.assertEqual(self.scanner.world_folder(WORLD),self.root)
        for name in("..","../server/"+WORLD,"a\\b","","C:x"): self.assertIsNone(self.scanner.world_folder(name))
        self.assertIsNone(self.scanner.regions(WORLD,"a:../../b")); self.assertEqual(self.scanner.regions(WORLD,"-1"),self.root/"DIM-1"/"region"); self.assertEqual(self.scanner.regions(WORLD,"a:b"),self.root/"dimensions"/"a"/"b"/"region")
        (self.home/"map.json").write_text(json.dumps({"worlds":{"Elsewhere":str(self.root)}})); self.assertEqual(self.scanner.world_folder("Elsewhere"),self.root)

    def test_versions(self): self.save({(0,0):modern(0,0)},7); self.assertEqual(self.scanner.versions(self.office),{f"{WORLD}|{OVER}|0|0":7})


if __name__=="__main__": unittest.main()
