package dev.autoplayer.core;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.zip.GZIPInputStream;
import static dev.autoplayer.core.Tests.*;

/** The sums of a census, its command and its own mailbox. */
final class CensusTests {
    /** The body of /api/census as text. */
    private static String read(BridgeServer b) throws Exception {
        try (Socket s = new Socket("127.0.0.1",port(b))) {
            s.getOutputStream().write((head(b,"GET /api/census","")+"\r\n").getBytes(StandardCharsets.UTF_8));
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] part = new byte[4096];
            InputStream in = s.getInputStream();
            for (int n;(n = in.read(part))>0;) out.write(part,0,n);
            byte[] all = out.toByteArray();
            int at = new String(all,StandardCharsets.ISO_8859_1).indexOf("\r\n\r\n")+4;
            out.reset();
            try (InputStream zip = new GZIPInputStream(new ByteArrayInputStream(all,at,all.length-at))) { for (int n;(n = zip.read(part))>0;) out.write(part,0,n); }
            return new String(out.toByteArray(),StandardCharsets.UTF_8);
        }
    }
    static void add(Map<String,Test> all) {
        all.put("census command",() -> {
            Command c = Command.parse("{\"action\":\"census\",\"session\":\"s\"}");
            same("96 false true",c.count+" "+c.placed+" "+c.sound());
            c = Command.parse("{\"action\":\"census\",\"session\":\"s\",\"x\":-5,\"y\":0,\"z\":9,\"range\":160}");
            same("160 true -5 9 true",c.count+" "+c.placed+" "+c.x+" "+c.z+" "+c.sound());
            for (String more : new String[]{"\"range\":15","\"range\":161","\"x\":1","\"count\":20"}) refuses("{\"action\":\"census\",\"session\":\"s\","+more+"}");
        });
        all.put("census chunks",() -> {
            List<int[]> all16 = Tally.chunks(-8,8,16);
            same(9,all16.size());
            same("[-1, 0]",Arrays.toString(all16.get(0)));
            Set<String> seen = new HashSet<>();
            for (int[] c : Tally.chunks(1000,-1000,Tally.MOST)) seen.add(c[0]+"/"+c[1]);
            same(21*21,seen.size());
        });
        all.put("census says only what it saw",() -> {
            same("{\"dark\":[],\"chunks\":[]}",Json.write(new Tally().report()));
            Tally t = new Tally();
            t.open(1,2); t.dark(); t.dark(); t.block("a:b"); t.machine(GridJobs.row("id","a:b"));  // Half read, for example a machine that still looks at its walls.
            t.open(-3,-4);
            t.plant(32,30,true); t.plant(32,0,false); t.drawn(20); t.battery(5,10);
            t.chest("Coal",5); t.chest("Coal",Long.MAX_VALUE); t.slots(3,27); t.slots(0,27); t.tank("Benzene",500,1000); t.tank("Benzene",0,1000); t.seed(""); t.seed("wheat");
            t.open(9,9); t.drawn(0); t.seed("");
            t.open(-3,5); t.block("a:b"); t.block("a:b");
            same("{\"dark\":[[1,2]],\"chunks\":[{\"at\":[-3,-4],\"power\":{\"plants\":2,\"full\":32,\"made\":30,\"drawn\":20},\"stored\":[5,10],\"tanks\":{\"Benzene\":[500,2000]},"
                    +"\"stock\":{\"Coal\":"+Long.MAX_VALUE+"},\"slots\":[3,54],\"seeds\":[\"wheat\"]},{\"at\":[-3,5],\"blocks\":{\"a:b\":2}}]}",Json.write(t.report()));
        });
        all.put("census notes a network once",() -> {
            Tally t = new Tally();
            t.open(4,-4);
            t.chest("Coal",5);  // It may hang on the network, so the two stay apart.
            t.network("n",12,Arrays.asList(new int[]{4,-4},new int[]{5,-4}),new long[]{50,100,10,63});
            t.stored("Coal",7); t.stored("Coal",1);
            String said = Json.write(t.report());
            yes(said.contains("\"stock\":{\"Coal\":5},\"network\":{\"id\":\"n\",\"nodes\":12,\"powered\":true,\"stores\":[[4,-4],[5,-4]],\"stock\":{\"Coal\":8},\"slots\":[31,63]}"),said);
            t.network("n",12,Arrays.asList(new int[]{4,-4}),new long[4]);
            said = Json.write(t.report());
            yes(said.contains("\"stock\":{}}") && !said.contains("slots"),said);  // Only storage buses.
            t.network("n",12,Arrays.asList(new int[]{4,-4}),null);
            yes(Json.write(t.report()).contains("\"powered\":false,\"stores\":[[4,-4]]}"),"A network without power says nothing about goods");
        });
        all.put("census sums",() -> {
            same("[0, 63]",Arrays.toString(Tally.kinds(new long[]{100,100,1,63})));
            same("[63, 63]",Arrays.toString(Tally.kinds(new long[]{0,100,0,63})));
            yes(Tally.able(true,0,0) && Tally.able(false,500,1000) && !Tally.able(false,499,1000) && !Tally.able(false,0,0),"able");
        });
        all.put("census has its own mailbox",() -> {
            try (BridgeServer b = new BridgeServer(0)) {
                b.publish(java.util.Collections.singletonMap("status","ready"));
                String token = token(b), ask = "{\"action\":\"census\",\"session\":\"abc\"}";
                same("503",call(port(b),head(b,"GET /api/census",""),null)[0]);
                same("202",post(b,token,WALK)[0]);
                same("202",post(b,token,ask)[0]);  // A worker's command waits, and this still gets in.
                same("409",post(b,token,WALK)[0]);
                same("census walk",b.look().action+" "+b.poll().action);
                yes(b.look()==null,"Twice");
                b.census("{\"ok\":true,\"name\":\"é\"}");
                same("{\"ok\":true,\"name\":\"é\"}",read(b));
                b.discard();
                same("503",call(port(b),head(b,"GET /api/census",""),null)[0]);
            }
        });
    }
}
