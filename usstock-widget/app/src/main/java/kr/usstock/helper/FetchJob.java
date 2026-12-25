package kr.usstock.helper;

import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;

/** 인터넷이 연결됐을 때 새 결과를 받아 위젯을 다시 그린다. 실패하면 간격을 늘려 다시 시도한다. */
public class FetchJob extends JobService {
    static void start(Context c) {
        c.getSystemService(JobScheduler.class).schedule(
                new JobInfo.Builder(1, new ComponentName(c, FetchJob.class))
                        .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                        .build());
    }

    @Override
    public boolean onStartJob(JobParameters p) {
        new Thread(() -> {
            boolean ok = Store.fetch(this);
            StockWidget.draw(this, null);
            jobFinished(p, !ok);
        }).start();
        return true;
    }

    @Override
    public boolean onStopJob(JobParameters p) {
        return true;
    }
}
