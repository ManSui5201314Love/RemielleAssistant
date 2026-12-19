package io.github.remielle.assistant;

import org.junit.Test;

import static io.github.remielle.assistant.Flow.Action.*;
import static io.github.remielle.assistant.Flow.Scene.*;
import static org.junit.Assert.*;

public class FlowTest {
    @Test public void previewNeverTapsAndOldPreferenceIsSafe() {
        assertEquals(Flow.Goal.PREVIEW, Flow.goalFrom(null));
        assertEquals(Flow.Goal.PREVIEW, Flow.goalFrom("OLD"));
        Flow task = new Flow(Flow.goalFrom("PREVIEW"), 0);
        assertEquals(WAIT, task.step(BLANK, -1, -1, 0));
        assertEquals(WAIT, task.step(BLANK, -1, -1, 900));
        assertEquals(WAIT, task.step(TITLE, -1, -1, 1800));
        assertEquals(SUCCESS, task.step(TITLE, -1, -1, 2700));
        assertEquals(SUCCESS, task.step(STREET, 1000, 45, 3600));
    }

    @Test public void titleMustBeStableAndCanOnlyBeTappedOnce() {
        Flow task = new Flow(Flow.Goal.STREET, 0);
        assertEquals(WAIT, task.step(TITLE, -1, -1, 0));
        assertEquals(WAIT, task.step(OTHER, -1, -1, 850));
        assertEquals(WAIT, task.step(TITLE, -1, -1, 1700));
        assertEquals(WAIT, task.step(TITLE, -1, -1, 1800));
        assertEquals(WAIT, task.step(TITLE, -1, -1, 7100));
        assertEquals(ENTER, task.step(TITLE, -1, -1, 8000));
        assertEquals(WAIT, task.step(TITLE, -1, -1, 8900));
        assertEquals(WAIT, task.step(STREET, -1, -1, 9800));
        assertEquals(SUCCESS, task.step(STREET, -1, -1, 10700));
    }

    @Test public void guideNeedsTwoAlignedTargetsAndConfirmedDestination() {
        Flow task = new Flow(Flow.Goal.GUIDE, 0);
        assertEquals(WAIT, task.step(GUIDE, -1, -1, 100));
        assertEquals(WAIT, task.step(GUIDE, -1, -1, 1100));
        assertEquals(WAIT, task.step(STREET, -1, -1, 2100));
        assertEquals(WAIT, task.step(STREET, -1, -1, 3100));
        assertEquals(WAIT, task.step(STREET, 996, 40, 4100));
        assertEquals(WAIT, task.step(STREET, 1020, 40, 5100));
        assertEquals(OPEN_GUIDE, task.step(STREET, 1021, 42, 6100));
        assertEquals(WAIT, task.step(STREET, 1021, 42, 7100));
        assertEquals(WAIT, task.step(GUIDE, -1, -1, 8100));
        assertEquals(SUCCESS, task.step(GUIDE, -1, -1, 9100));
    }

    @Test public void noSuccessFromTapOrExpiredFrame() {
        Flow task = new Flow(Flow.Goal.GUIDE, 0);
        task.step(STREET, 1012, 40, 100);
        assertEquals(OPEN_GUIDE, task.step(STREET, 1012, 40, 1000));
        assertEquals(WAIT, task.step(GUIDE, -1, -1, Flow.LIMIT_MS - 850));
        assertEquals(TIMEOUT, task.step(GUIDE, -1, -1, Flow.LIMIT_MS));
        assertEquals(TIMEOUT, task.step(GUIDE, -1, -1, Flow.LIMIT_MS + 1000));
        assertTrue(task.timeoutMessage().contains("未能确认"));
    }

    @Test public void interruptionRequiresFreshEvidenceWithoutRepeatingActions() {
        Flow task = new Flow(Flow.Goal.GUIDE, 0);
        assertEquals(WAIT, task.step(TITLE, -1, -1, 100));
        task.breakSequence();
        assertEquals(WAIT, task.step(TITLE, -1, -1, 2000));
        assertEquals(ENTER, task.step(TITLE, -1, -1, 3000));
        task.breakSequence();
        assertEquals(WAIT, task.step(TITLE, -1, -1, 4000));
        assertEquals(WAIT, task.step(TITLE, -1, -1, 5000));
        assertEquals(WAIT, task.step(STREET, 1004, 48, 6000));
        task.breakSequence();
        assertEquals(WAIT, task.step(STREET, 1004, 48, 8000));
        assertEquals(OPEN_GUIDE, task.step(STREET, 1004, 48, 9000));
        task.breakSequence();
        assertEquals(WAIT, task.step(GUIDE, -1, -1, 11000));
        assertEquals(SUCCESS, task.step(GUIDE, -1, -1, 12000));
    }

    @Test public void onlyCorrectDisplayAndResumedGameAreEligible() {
        String main = "Display #0 (activities from top to bottom):\n"
            + "    topResumedActivity=ActivityRecord{0 u0 com.miHoYo.Nap/.Main t1}\n";
        String second = "Display #12 (activities from top to bottom):\n";
        String record = "ActivityRecord{1aa u0 com.miHoYo.Nap/.UnityPlayerActivity t9}";
        assertTrue(GameWindow.alreadyOpen(main));
        assertFalse(GameWindow.alreadyOpen(main.replace("Nap/", "Nap.bilibili/")));
        assertTrue(GameWindow.hasDisplayList("ACTIVITY MANAGER ACTIVITIES\n" + main));
        assertFalse(GameWindow.hasDisplayList("Permission denied"));
        assertFalse(GameWindow.focused(second + "  Resumed activities in task display areas:\n"
            + "    ResumedActivity: " + record, 12));
        assertFalse(GameWindow.focused(second + "  topResumedActivity=null\n"
            + "  mResumedActivity: " + record, 12));
        assertFalse(GameWindow.focused(main, 0));
        assertFalse(GameWindow.focused(main, 12));
        assertFalse(GameWindow.focused(main + second + "* Hist #1: " + record, 12));
        assertTrue(GameWindow.focused(main + second + " mResumedActivity: " + record, 12));
        assertTrue(GameWindow.focused(second + "  topResumedActivity=" + record, 12));
        assertFalse(GameWindow.focused(second + "  topResumedActivity=" + record, 1));
        assertFalse(GameWindow.focused(second + "  topResumedActivity="
            + record.replace("Nap/", "Nap.bilibili/"), 12));
        assertFalse(GameWindow.focused(second + "  topResumedActivity="
            + record.replace("Nap/", "Nap.bilibili/") + "\n  mResumedActivity: " + record, 12));
        assertFalse(GameWindow.focused(second + main, 12));
        assertFalse(GameWindow.focused("", 12));
        assertFalse(GameWindow.guideArea(640, 626));
        assertFalse(GameWindow.guideArea(1024, 130));
        assertTrue(GameWindow.guideArea(980, 30));
    }
}
