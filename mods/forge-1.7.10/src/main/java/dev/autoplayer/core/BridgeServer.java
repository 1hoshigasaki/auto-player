package dev.autoplayer.core;

import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;
import java.util.zip.GZIPOutputStream;

/**
 * HTTP workers exchange immutable snapshots and requests with the Minecraft thread. Loopback only.
 * Written on a plain socket. The mod loader of 1.7.10 has its own class loader, and on newer Java it may not find com.sun.net.httpserver.
 */
public final class BridgeServer implements AutoCloseable {
    private static final class Pending {
        final Command command;
        final long expires;
        Pending(Command command,long expires) { this.command = command; this.expires = expires; }
        boolean old() { return System.nanoTime()-expires>0; }
    }
    private static final int HEAD = 8192, BODY = 16384;
    private static final long PATIENCE = 2_000_000_000L, FOREVER = Long.MAX_VALUE/4;
    private final AtomicReference<Pending> inbox = new AtomicReference<>();
    private final String token = UUID.randomUUID().toString(), host;
    private final ServerSocket socket;
    private final ThreadPoolExecutor workers = new ThreadPoolExecutor(3,3,0,TimeUnit.SECONDS,new ArrayBlockingQueue<Runnable>(12),task -> {
        Thread t = new Thread(task,"auto-player-http");
        t.setDaemon(true);
        return t;
    });
    private volatile String snapshot = "{\"status\":\"starting\"}";
    /** The recipe list, already packed with gzip. */
    public volatile byte[] catalog;

    /** The last census, packed too. It has its own mailbox, so whoever counts never crosses a worker on the same bot. */
    private volatile byte[] census;
    private final AtomicReference<Pending> looks = new AtomicReference<>();

    public BridgeServer(int port) throws IOException {
        socket = new ServerSocket();
        socket.bind(new InetSocketAddress(InetAddress.getByAddress(new byte[]{127,0,0,1}),port),12);
        host = "127.0.0.1:"+socket.getLocalPort();
        Thread door = new Thread(this::listen,"auto-player-door");
        door.setDaemon(true);
        door.start();
    }
    public String url() { return "http://"+host; }
    public void publish(Object state) { snapshot = Json.write(state); }
    public Command poll() {
        Pending next = inbox.getAndSet(null);
        return next==null || next.old() ? null : next.command;
    }
    public Command look() {
        Pending next = looks.getAndSet(null);
        return next==null || next.old() ? null : next.command;
    }
    public void census(String json) {
        ByteArrayOutputStream bytes = new ByteArrayOutputStream();
        try (GZIPOutputStream out = new GZIPOutputStream(bytes)) { out.write(json.getBytes(StandardCharsets.UTF_8)); }
        catch (IOException never) { return; }
        census = bytes.toByteArray();
    }
    public void discard() { inbox.set(null); looks.set(null); census = null; }
    @Override public void close() {
        try { socket.close(); } catch (IOException ignored) {}
        workers.shutdownNow();
    }

    private void listen() {
        while (!socket.isClosed()) {
            Socket guest;
            try { guest = socket.accept(); }
            catch (IOException e) {
                if (socket.isClosed()) return;
                try { Thread.sleep(50); } catch (InterruptedException stop) { return; }
                continue;
            }
            try { workers.execute(() -> serve(guest)); }
            catch (RejectedExecutionException full) { quiet(guest); }
        }
    }
    private static void quiet(Socket guest) { try { guest.close(); } catch (IOException ignored) {} }

    private void serve(Socket guest) {
        try {
            guest.setSoTimeout(5000);
            InputStream in = new BufferedInputStream(guest.getInputStream());
            Answer answer;
            try { answer = answer(in); }
            catch (IllegalArgumentException bad) { answer = error(400,"Invalid request"); }
            OutputStream out = guest.getOutputStream();
            StringBuilder head = new StringBuilder("HTTP/1.1 "+answer.code+" "+(answer.code<300 ? "OK" : "Error")+"\r\n");
            for (Map.Entry<String,String> e : answer.headers.entrySet()) head.append(e.getKey()).append(": ").append(e.getValue()).append("\r\n");
            out.write(head.append("\r\n").toString().getBytes(StandardCharsets.ISO_8859_1));
            out.write(answer.body);
            out.flush();
            // Closing with unread input makes Windows reset the connection, and the caller would lose the answer.
            guest.shutdownOutput();
            guest.setSoTimeout(200);
            byte[] rest = new byte[4096];
            for (int i=0;i<64 && in.read(rest)>=0;i++);
        } catch (IOException | RuntimeException ignored) {  // The caller is gone. The game goes on.
        } finally { quiet(guest); }
    }

    private static final class Answer {
        final int code;
        final byte[] body;
        final Map<String,String> headers = new LinkedHashMap<>();
        Answer(int code,String mime,byte[] body) {
            this.code = code;
            this.body = body;
            headers.put("Content-Type",mime);
            headers.put("Content-Length",String.valueOf(body.length));
            headers.put("Connection","close");
            headers.put("Cache-Control","no-store");
            headers.put("X-Content-Type-Options","nosniff");
            headers.put("Content-Security-Policy","default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'");
        }
    }
    private static Answer json(int code,String body) { return new Answer(code,"application/json; charset=utf-8",body.getBytes(StandardCharsets.UTF_8)); }
    private static Answer error(int code,String text) { return json(code,Json.write(Collections.singletonMap("error",text))); }

    private static String line(InputStream in,int[] left) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        for (int c;(c = in.read())!='\n';) {
            if (c<0 || --left[0]<0) throw new IllegalArgumentException("Bad head");
            if (c!='\r') out.write(c);
        }
        return new String(out.toByteArray(),StandardCharsets.ISO_8859_1);
    }

    private Answer answer(InputStream in) throws IOException {
        int[] left = {HEAD};
        String[] first = line(in,left).split(" ");
        if (first.length!=3 || !first[2].startsWith("HTTP/1.")) return error(400,"Invalid request");
        Map<String,String> req = new HashMap<>();
        for (String row;!(row = line(in,left)).isEmpty();) {
            int colon = row.indexOf(':');
            if (colon<1) return error(400,"Invalid header");
            if (req.put(row.substring(0,colon).toLowerCase(Locale.ROOT),row.substring(colon+1).trim())!=null) return error(400,"Repeated header");
        }
        String origin = req.get("origin"), path = first[1];
        // The Host check stops web pages that point their own name at this PC.
        if (!host.equals(req.get("host")) || origin!=null && !url().equals(origin)) return error(403,"Use "+url());
        if (first[0].equals("GET")) {
            if (path.equals("/api/state")) {
                Answer state = json(200,snapshot);
                state.headers.put("X-Auto-Player",token);
                return state;
            }
            if (path.equals("/api/recipes") || path.equals("/api/census")) {
                boolean count = path.endsWith("census");
                byte[] bytes = count ? census : catalog;
                if (bytes==null) return error(503,count ? "Send the command census first" : "Waiting for a private world and recipe scan");
                Answer list = new Answer(200,"application/json",bytes);
                list.headers.put("Content-Encoding","gzip");
                return list;
            }
            if (path.equals("/")) return new Answer(200,"text/plain; charset=utf-8","Auto Player bridge for 1.7.10. See /api/state".getBytes(StandardCharsets.UTF_8));
            return error(404,"Unknown endpoint");
        }
        if (!first[0].equals("POST") || !path.equals("/api/command")) return error(405,"Unsupported request");
        if (!token.equals(req.get("x-auto-player")) || !"application/json".equalsIgnoreCase(req.get("content-type")))
            return error(403,"Read state first and send a JSON command");
        String length = req.get("content-length");
        if (req.containsKey("transfer-encoding") || length==null || !length.matches("[0-9]{1,9}")) return error(411,"Send a Content-Length");
        int size = Integer.parseInt(length);
        if (size>BODY) return error(413,"Request too large");
        byte[] body = new byte[size];
        for (int at=0,n;at<size;at+=n) if ((n = in.read(body,at,size-at))<0) return error(400,"Request ended early");
        Command cmd;
        try { cmd = Command.parse(new String(body,StandardCharsets.UTF_8)); }
        catch (IllegalArgumentException bad) { return error(400,bad.getMessage()); }
        if (cmd.action.equals("stop")) inbox.set(new Pending(cmd,System.nanoTime()+FOREVER));  // Goes first, even while the game is paused.
        else if (cmd.action.equals("census")) looks.set(new Pending(cmd,System.nanoTime()+PATIENCE));
        else {
            Pending prior = inbox.get();
            if (prior!=null && !prior.old() || !inbox.compareAndSet(prior,new Pending(cmd,System.nanoTime()+PATIENCE)))
                return error(409,"Another command is pending");
        }
        return json(202,"{\"queued\":true}");
    }
}
