package kr.usstock.helper;

import android.app.Activity;
import android.appwidget.AppWidgetManager;
import android.content.ComponentName;
import android.os.Bundle;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;
import org.json.JSONObject;

/** 위젯을 눌렀을 때 나오는 자세한 화면. */
public class MainActivity extends Activity {
    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        setContentView(R.layout.activity);
        findViewById(R.id.refresh).setOnClickListener(v -> refresh());
        findViewById(R.id.pin).setOnClickListener(v -> pin());
    }

    @Override
    protected void onResume() {
        super.onResume();
        show();
        refresh();
    }

    private void refresh() {
        ((TextView) findViewById(R.id.status)).setText(R.string.loading);
        new Thread(() -> {
            Store.fetch(getApplicationContext());
            StockWidget.draw(getApplicationContext(), null);
            runOnUiThread(this::show);
        }).start();
    }

    private void pin() {
        AppWidgetManager m = getSystemService(AppWidgetManager.class);
        if (!m.isRequestPinAppWidgetSupported()
                || !m.requestPinAppWidget(new ComponentName(this, StockWidget.class), null, null)) {
            Toast.makeText(this, "홈 화면을 길게 눌러 위젯에서 미국주식도우미를 골라 주세요", Toast.LENGTH_LONG).show();
        }
    }

    private void show() {
        JSONObject d = Store.load(this);
        TextView status = findViewById(R.id.status);
        status.setText(Store.status(this, d));
        status.setTextColor(getColor(Store.warn(this, d) ? R.color.warn : R.color.sub));
        if (d == null) return;
        ((TextView) findViewById(R.id.counts)).setText(Store.counts(d));
        LinearLayout list = findViewById(R.id.list);
        list.removeAllViews();
        for (Store.Row r : Store.rows(d, true)) {
            View v = getLayoutInflater().inflate(RowsService.layout(r.type), list, false);
            TextView title = v.findViewById(R.id.title);
            title.setText(r.title);
            if (r.type == Store.ITEM) {
                TextView right = v.findViewById(R.id.right);
                right.setText(r.right);
                right.setTextColor(getColor(r.color));
                ((TextView) v.findViewById(R.id.sub)).setText(r.sub);
            } else {
                title.setTextColor(getColor(r.color));
            }
            list.addView(v);
        }
    }
}
