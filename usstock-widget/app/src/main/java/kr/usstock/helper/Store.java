package kr.usstock.helper;

import android.content.Context;
import android.content.SharedPreferences;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** 분석 결과를 받아 저장하고, 위젯과 앱 화면이 함께 쓰는 줄 목록으로 바꾼다. */
final class Store {
    static final String URL =
            "https://raw.githubusercontent.com/hoe0414hoe0414-ux/knews-x-app/us-widget/latest.json";
    /** 분석은 매일 돈다. 이보다 오래되면 자동 분석이 멈춘 것이다. */
    private static final long STALE_SECONDS = 30 * 3600;

    static final int SECTION = 0, ITEM = 1, NOTE = 2;

    static final class Row {
        final int type, color;
        final String title, right, sub;

        Row(int type, int color, String title, String right, String sub) {
            this.type = type;
            this.color = color;
            this.title = title;
            this.right = right;
            this.sub = sub;
        }
    }

    private Store() {}

    private static SharedPreferences prefs(Context c) {
        return c.getSharedPreferences("data", Context.MODE_PRIVATE);
    }

    /** 새 결과를 받는다. 실패하면 마지막 결과는 그대로 두고 false. */
    static boolean fetch(Context c) {
        try {
            HttpURLConnection h = (HttpURLConnection) new URL(URL).openConnection();
            h.setConnectTimeout(15000);
            h.setReadTimeout(15000);
            h.setUseCaches(false);
            try {
                if (h.getResponseCode() != 200) throw new IOException("HTTP " + h.getResponseCode());
                ByteArrayOutputStream out = new ByteArrayOutputStream();
                byte[] buf = new byte[8192];
                try (InputStream in = h.getInputStream()) {
                    for (int n; (n = in.read(buf)) > 0; ) out.write(buf, 0, n);
                }
                save(c, new String(out.toByteArray(), StandardCharsets.UTF_8));
            } finally {
                h.disconnect();
            }
            return true;
        } catch (IOException | JSONException e) {
            prefs(c).edit().putBoolean("failed", true).apply();
            return false;
        }
    }

    static void save(Context c, String json) throws JSONException {
        new JSONObject(json).getString("session_label"); // 깨진 파일로 덮어쓰지 않게 먼저 확인
        prefs(c).edit().putString("json", json).putBoolean("failed", false).apply();
    }

    static JSONObject load(Context c) {
        try {
            String s = prefs(c).getString("json", null);
            return s == null ? null : new JSONObject(s);
        } catch (JSONException e) {
            return null;
        }
    }

    static String counts(JSONObject d) {
        return "매수 " + size(d, "buy") + " · 홀딩 " + size(d, "hold") + " · 매도 " + size(d, "sell");
    }

    static boolean stale(JSONObject d) {
        return System.currentTimeMillis() / 1000 - d.optLong("checked_at") > STALE_SECONDS;
    }

    static boolean warn(Context c, JSONObject d) {
        return d == null ? prefs(c).getBoolean("failed", false) : stale(d);
    }

    static String status(Context c, JSONObject d) {
        boolean failed = prefs(c).getBoolean("failed", false);
        if (d == null) return failed ? "인터넷 연결을 확인하고 새로고침해 주세요" : c.getString(R.string.loading);
        String s = d.optString("session_label") + " · 나스닥 " + d.optString("regime");
        if (stale(d)) return (failed ? "연결 안 됨 · " : "분석 지연 · ") + s;
        return s;
    }

    private static int size(JSONObject d, String k) {
        JSONArray a = d.optJSONArray(k);
        return a == null ? 0 : a.length();
    }

    static List<Row> rows(JSONObject d, boolean detail) {
        List<Row> out = new ArrayList<>();
        if (d == null) return out;
        section(out, d, "buy", "매수", "새로 살 종목 없음", R.color.buy, detail);
        section(out, d, "hold", "홀딩", "들고 있을 종목 없음", R.color.hold, detail);
        section(out, d, "sell", "매도", "팔 종목 없음", R.color.sell, detail);
        String failed = join(d.optJSONArray("failed"));
        if (!failed.isEmpty()) out.add(new Row(NOTE, R.color.warn, "시세를 못 받아 빠진 종목: " + failed, "", ""));
        if (detail) {
            JSONArray groups = d.optJSONArray("groups");
            for (int g = 0; groups != null && g < groups.length(); g++) {
                JSONObject o = groups.optJSONObject(g);
                out.add(new Row(SECTION, R.color.sub, o.optString("title"), "", ""));
                JSONArray a = o.optJSONArray("rows");
                for (int i = 0; a != null && i < a.length(); i++) {
                    JSONObject r = a.optJSONObject(i);
                    out.add(new Row(ITEM, R.color.text, r.optString("title"), "", r.optString("text")));
                }
            }
            String waiting = join(d.optJSONArray("waiting"));
            if (!waiting.isEmpty()) {
                out.add(new Row(NOTE, R.color.sub, "상장한 지 얼마 안 돼 아직 분석할 수 없는 종목: " + waiting, "", ""));
            }
            out.add(new Row(NOTE, R.color.sub,
                    "홀딩과 매도는 실제 계좌가 아니라, 신호대로 다음 장 시작가에 샀다고 보고 계산해요. 투자 판단은 본인 책임이에요.", "", ""));
        }
        return out;
    }

    private static void section(List<Row> out, JSONObject d, String key, String label, String none, int color,
            boolean detail) {
        out.add(new Row(SECTION, color, label, "", ""));
        JSONArray a = d.optJSONArray(key);
        if (a == null || a.length() == 0) {
            out.add(new Row(NOTE, R.color.sub, none, "", ""));
            return;
        }
        for (int i = 0; i < a.length(); i++) {
            JSONObject o = a.optJSONObject(i);
            String sub = o.optString("sub") + (detail ? "\n" + o.optString("rate") : "");
            out.add(new Row(ITEM, color, o.optString("name") + "  " + o.optString("ticker"), o.optString("right"), sub));
        }
    }

    private static String join(JSONArray a) {
        StringBuilder s = new StringBuilder();
        for (int i = 0; a != null && i < a.length(); i++) s.append(i > 0 ? ", " : "").append(a.optString(i));
        return s.toString();
    }
}
