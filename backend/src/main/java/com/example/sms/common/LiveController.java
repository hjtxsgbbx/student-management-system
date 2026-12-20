package com.example.sms.common;

import com.example.sms.auth.AuthContext;
import java.util.List;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.context.request.async.DeferredResult;
import static com.example.sms.common.LiveUpdates.*;

/** A long poll carries no business data. A changed counter tells the client to re-read with its own permissions. */
@RestController
public class LiveController {
    private final LiveUpdates updates;
    private record Watch(Recipient user, Cursor seen, DeferredResult<Cursor> result) {}
    private final Set<Watch> waiting=ConcurrentHashMap.newKeySet();

    public LiveController(LiveUpdates updates) { this.updates=updates; }

    @GetMapping("/api/live")
    public Object changes(@RequestParam(required=false) Long lessons,@RequestParam(required=false) Long grades,
                          @RequestParam(defaultValue="0") long calendar) {
        var user=AuthContext.require();
        Cursor now=updates.current(user);
        if (lessons==null || grades==null || lessons!=now.lessons() || grades!=now.grades() || calendar!=now.calendar()) return now;
        var result=new DeferredResult<Cursor>(20_000L,now);
        Watch watch=new Watch(new Recipient(user),now,result);
        result.onCompletion(()->waiting.remove(watch));
        result.onError(error->waiting.remove(watch));
        waiting.add(watch);
        return result;
    }

    // Batch all tabs and devices on this node. No worker or database connection is held while waiting.
    @Scheduled(fixedDelay=850)
    public void deliver() {
        if (waiting.isEmpty()) return;
        List<Watch> batch=List.copyOf(waiting);
        var latest=updates.load(batch.stream().map(Watch::user).distinct().toList());
        for (Watch watch:batch) {
            var cursor=latest.getOrDefault(watch.user,EMPTY);
            if (!cursor.equals(watch.seen) && waiting.remove(watch)) watch.result.setResult(cursor);
        }
    }
}
