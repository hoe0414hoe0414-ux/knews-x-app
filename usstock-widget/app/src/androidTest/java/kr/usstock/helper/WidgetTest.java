package kr.usstock.helper;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

import android.app.Instrumentation;
import android.appwidget.AppWidgetHost;
import android.appwidget.AppWidgetHostView;
import android.appwidget.AppWidgetManager;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.os.ParcelFileDescriptor;
import android.widget.FrameLayout;
import android.widget.ListView;
import android.widget.TextView;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import java.io.FileOutputStream;
import java.io.InputStream;
import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;

/** 실제 위젯 호스트에 위젯을 올려 그려지는지 확인하고 화면을 저장한다. */
@RunWith(AndroidJUnit4.class)
public class WidgetTest {
    private final Instrumentation ins = InstrumentationRegistry.getInstrumentation();
    private final Context c = ins.getTargetContext();

    @Test
    public void widgetShowsRealAndFullData() throws Exception {
        assertTrue("실제 결과 파일을 받아야 한다", Store.fetch(c));
        try (InputStream in = new ParcelFileDescriptor.AutoCloseInputStream(ins.getUiAutomation()
                .executeShellCommand("appwidget grantbind --package " + c.getPackageName() + " --user 0"))) {
            while (in.read() >= 0) { }
        }
        MainActivity a = (MainActivity) ins.startActivitySync(
                new Intent(c, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        Thread.sleep(4000);
        shot("app");

        AppWidgetManager m = AppWidgetManager.getInstance(c);
        ComponentName provider = new ComponentName(c, StockWidget.class);
        AppWidgetHost host = new AppWidgetHost(c, 7);
        int id = host.allocateAppWidgetId();
        assertTrue(m.bindAppWidgetIdIfAllowed(id, provider));
        AppWidgetHostView[] v = new AppWidgetHostView[1];
        float dp = c.getResources().getDisplayMetrics().density;
        ins.runOnMainSync(() -> {
            host.startListening();
            v[0] = host.createView(a, id, m.getAppWidgetInfo(id));
            FrameLayout f = new FrameLayout(a);
            f.setBackgroundColor(0xFF6E8CA8);
            FrameLayout.LayoutParams p = new FrameLayout.LayoutParams((int) (360 * dp), (int) (300 * dp));
            p.topMargin = (int) (60 * dp);
            p.leftMargin = (int) (16 * dp);
            f.addView(v[0], p);
            a.setContentView(f);
        });
        StockWidget.draw(c, null);
        Thread.sleep(5000);
        shot("widget-real");
        JSONObject real = Store.load(c);
        assertNotNull(real);
        assertEquals(Store.counts(real), ((TextView) v[0].findViewById(R.id.counts)).getText().toString());
        assertEquals(Store.rows(real, false).size(), ((ListView) v[0].findViewById(R.id.rows)).getCount());

        real.put("checked_at", System.currentTimeMillis() / 1000);
        for (String[] s : new String[][] {
                {"buy", "엔비디아", "NVDA", "$132.82", "1번 · 다음 장 시작가에 매수 · 산 값 +5%에 매도"},
                {"hold", "⭐ 모놀리식 파워 시스템즈", "MPWR", "-4.0%", "1번+3번 · 12/10 $1,130.74 매수 · 9거래일 남음\n수익실현가 $1,187.28 · 손절가 $938.88 (-17%, 이전 저점 아래)\n⭐ 1번+3번 겹침 · 겹쳤을 때 과거 승률 100% (11/11)"},
                {"sell", "시놉시스", "SNPS", "-6.7%", "1번 · 10거래일 끝 · 다음 장 시작가에 매도 · 11/23 $428.47 매수"}}) {
            real.put(s[0], new org.json.JSONArray().put(new JSONObject().put("name", s[1]).put("ticker", s[2])
                    .put("right", s[3]).put("sub", s[4]).put("rate", "이 종목 과거 승률 90% (9/10)")));
        }
        Store.save(c, real.toString());
        StockWidget.draw(c, null);
        Thread.sleep(4000);
        shot("widget-sample");
        assertEquals("매수 1 · 홀딩 1 · 매도 1", ((TextView) v[0].findViewById(R.id.counts)).getText().toString());
    }

    private void shot(String name) throws Exception {
        Bitmap b = ins.getUiAutomation().takeScreenshot();
        try (FileOutputStream o = c.openFileOutput(name + ".png", Context.MODE_PRIVATE)) {
            b.compress(Bitmap.CompressFormat.PNG, 100, o);
        }
    }
}
