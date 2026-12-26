package dev.autoplayer.core;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Strict JSON for short commands and state snapshots. An own one, so the core needs nothing but Java 8. */
public final class Json {
    /** Keeps the text of a number, so a command can tell 1 from 1.0. */
    static final class Num {
        final String text;
        Num(String text) { this.text = text; }
        @Override public String toString() { return text; }
    }
    private static final int DEEPEST = 16;
    private final String text;
    private int at;
    private Json(String text) { this.text = text; }

    public static Object parse(String text) {
        Json in = new Json(text);
        Object value = in.value(0);
        in.space();
        if (in.at!=text.length()) throw in.bad();
        return value;
    }
    private IllegalArgumentException bad() { return new IllegalArgumentException("Invalid JSON at "+at); }
    private void space() { while (at<text.length() && " \t\r\n".indexOf(text.charAt(at))>=0) at++; }
    private char next() {
        if (at>=text.length()) throw bad();
        return text.charAt(at++);
    }
    private boolean take(char c) {
        space();
        if (at>=text.length() || text.charAt(at)!=c) return false;
        at++;
        return true;
    }
    private Object word(String word,Object value) {
        if (!text.startsWith(word,at)) throw bad();
        at += word.length();
        return value;
    }
    private Object value(int depth) {
        space();
        if (depth>DEEPEST || at>=text.length()) throw bad();
        switch (text.charAt(at)) {
            case '{': {
                at++;
                Map<String,Object> map = new LinkedHashMap<>();
                if (take('}')) return map;
                do {
                    space();
                    String key = string();
                    if (!take(':') || map.containsKey(key)) throw bad();
                    map.put(key,value(depth+1));
                } while (take(','));
                if (!take('}')) throw bad();
                return map;
            }
            case '[': {
                at++;
                List<Object> list = new ArrayList<>();
                if (take(']')) return list;
                do list.add(value(depth+1)); while (take(','));
                if (!take(']')) throw bad();
                return list;
            }
            case '"': return string();
            case 't': return word("true",true);
            case 'f': return word("false",false);
            case 'n': return word("null",null);
            default: {
                int from = at;
                while (at<text.length() && "+-.eE0123456789".indexOf(text.charAt(at))>=0) at++;
                String number = text.substring(from,at);
                if (!number.matches("-?(0|[1-9][0-9]*)(\\.[0-9]+)?([eE][+-]?[0-9]+)?")) throw bad();
                return new Num(number);
            }
        }
    }
    private String string() {
        if (next()!='"') throw bad();
        StringBuilder out = new StringBuilder();
        for (char c;(c = next())!='"';) {
            if (c<32) throw bad();
            if (c!='\\') { out.append(c); continue; }
            char e = next();
            int plain = "\"\\/bfnrt".indexOf(e);
            if (plain>=0) out.append("\"\\/\b\f\n\r\t".charAt(plain));
            else if (e=='u' && at+4<=text.length() && text.substring(at,at+4).matches("[0-9a-fA-F]{4}")) {
                out.append((char) Integer.parseInt(text.substring(at,at+4),16));
                at += 4;
            } else throw bad();
        }
        return out.toString();
    }

    public static String write(Object value) {
        StringBuilder out = new StringBuilder();
        write(out,value);
        return out.toString();
    }
    private static void write(StringBuilder out,Object value) {
        if (value instanceof Map) {
            char sep = '{';
            for (Map.Entry<?,?> e : ((Map<?,?>) value).entrySet()) {
                out.append(sep);
                quote(out,String.valueOf(e.getKey()));
                out.append(':');
                write(out,e.getValue());
                sep = ',';
            }
            out.append(sep=='{' ? "{}" : "}");
        } else if (value instanceof Iterable) {
            char sep = '[';
            for (Object part : (Iterable<?>) value) {
                out.append(sep);
                write(out,part);
                sep = ',';
            }
            out.append(sep=='[' ? "[]" : "]");
        } else if (value instanceof int[]) {
            char sep = '[';
            for (int part : (int[]) value) { out.append(sep).append(part); sep = ','; }
            out.append(sep=='[' ? "[]" : "]");
        } else if (value instanceof long[]) {
            char sep = '[';
            for (long part : (long[]) value) { out.append(sep).append(part); sep = ','; }
            out.append(sep=='[' ? "[]" : "]");
        } else if (value==null || value instanceof Boolean || value instanceof Num) out.append(value);
        else if (value instanceof Double || value instanceof Float) {
            double d = ((Number) value).doubleValue();
            // JSON has no word for infinity.
            out.append(Double.isNaN(d) || Double.isInfinite(d) ? "null" : value.toString());
        } else if (value instanceof Number) out.append(value);
        else quote(out,value.toString());
    }
    private static void quote(StringBuilder out,String text) {
        out.append('"');
        for (int i=0;i<text.length();i++) {
            char c = text.charAt(i);
            if (c=='"' || c=='\\') out.append('\\').append(c);
            else if (c<32 || c=='\u2028' || c=='\u2029' || Character.isSurrogate(c)) out.append(String.format("\\u%04x",(int) c));
            else out.append(c);
        }
        out.append('"');
    }
}
