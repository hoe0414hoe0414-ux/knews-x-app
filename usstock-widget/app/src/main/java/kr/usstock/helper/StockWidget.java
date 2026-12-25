package kr.usstock.helper;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.widget.RemoteViews;
import org.json.JSONObject;

/** 홈 화면 위젯. 30분마다, 그리고 새로고침을 누를 때 새 결과를 받는다. */
public class StockWidget extends AppWidgetProvider {
    static final String REFRESH = "kr.usstock.helper.REFRESH";

    @Override
    public void onUpdate(Context c, AppWidgetManager m, int[] ids) {
        draw(c, null);
        FetchJob.start(c);
    }

    @Override
    public void onReceive(Context c, Intent i) {
        super.onReceive(c, i);
        if (REFRESH.equals(i.getAction())) {
            draw(c, c.getString(R.string.loading));
            FetchJob.start(c);
        }
    }

    /** status 가 null 이면 저장된 결과의 상태 문구를 쓴다. */
    static void draw(Context c, String status) {
        AppWidgetManager m = AppWidgetManager.getInstance(c);
        JSONObject d = Store.load(c);
        for (int id : m.getAppWidgetIds(new ComponentName(c, StockWidget.class))) {
            RemoteViews v = new RemoteViews(c.getPackageName(), R.layout.widget);
            v.setTextViewText(R.id.counts, d == null ? c.getString(R.string.app_name) : Store.counts(d));
            v.setTextViewText(R.id.status, status != null ? status : Store.status(c, d));
            v.setTextColor(R.id.status, c.getColor(Store.warn(c, d) ? R.color.warn : R.color.sub));

            Intent rows = new Intent(c, RowsService.class);
            rows.setData(Uri.parse("widget://" + id));
            v.setRemoteAdapter(R.id.rows, rows);

            PendingIntent open = PendingIntent.getActivity(c, 0, new Intent(c, MainActivity.class),
                    PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
            v.setOnClickPendingIntent(R.id.head, open);
            // 목록 줄은 fillInIntent 를 합쳐야 해서 MUTABLE 이어야 한다. 대상은 이 앱으로 고정돼 있다.
            int mutable = android.os.Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0;
            v.setPendingIntentTemplate(R.id.rows, PendingIntent.getActivity(c, 1, new Intent(c, MainActivity.class),
                    PendingIntent.FLAG_UPDATE_CURRENT | mutable));
            v.setOnClickPendingIntent(R.id.refresh, PendingIntent.getBroadcast(c, 2,
                    new Intent(c, StockWidget.class).setAction(REFRESH),
                    PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
            m.updateAppWidget(id, v);
            m.notifyAppWidgetViewDataChanged(id, R.id.rows);
        }
    }
}
