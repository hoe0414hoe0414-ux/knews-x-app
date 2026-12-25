package kr.usstock.helper;

import android.content.Context;
import android.content.Intent;
import android.widget.RemoteViews;
import android.widget.RemoteViewsService;
import java.util.ArrayList;
import java.util.List;

/** 위젯 목록의 줄을 만든다. */
public class RowsService extends RemoteViewsService {
    @Override
    public RemoteViewsFactory onGetViewFactory(Intent i) {
        return new Factory(getApplicationContext());
    }

    private static final class Factory implements RemoteViewsFactory {
        private final Context c;
        private List<Store.Row> rows = new ArrayList<>();

        Factory(Context c) {
            this.c = c;
        }

        @Override public void onCreate() {}

        @Override public void onDataSetChanged() {
            rows = Store.rows(Store.load(c), false);
        }

        @Override public void onDestroy() {}

        @Override public int getCount() {
            return rows.size();
        }

        @Override public RemoteViews getViewAt(int p) {
            if (p >= rows.size()) return null;
            Store.Row r = rows.get(p);
            RemoteViews v = new RemoteViews(c.getPackageName(), layout(r.type));
            v.setTextViewText(R.id.title, r.title);
            if (r.type == Store.ITEM) {
                v.setTextViewText(R.id.right, r.right);
                v.setTextViewText(R.id.sub, r.sub);
                v.setTextColor(R.id.right, c.getColor(r.color));
                v.setOnClickFillInIntent(R.id.item, new Intent());
            } else {
                v.setTextColor(R.id.title, c.getColor(r.color));
                v.setOnClickFillInIntent(R.id.title, new Intent());
            }
            return v;
        }

        @Override public RemoteViews getLoadingView() {
            return null;
        }

        @Override public int getViewTypeCount() {
            return 3;
        }

        @Override public long getItemId(int p) {
            return p;
        }

        @Override public boolean hasStableIds() {
            return false;
        }
    }

    static int layout(int type) {
        return type == Store.SECTION ? R.layout.row_section : type == Store.ITEM ? R.layout.row_item : R.layout.row_note;
    }
}
