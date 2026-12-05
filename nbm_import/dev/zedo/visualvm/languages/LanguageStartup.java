package dev.zedo.visualvm.languages;

import org.openide.modules.ModuleInstall;
import org.openide.util.NbBundle;
import org.openide.windows.TopComponent;
import org.openide.windows.WindowManager;

public final class LanguageStartup extends ModuleInstall {
    @Override public void restored() {
        WindowManager windows = WindowManager.getDefault();
        windows.invokeWhenUIReady(() -> {
            // The window system restores names saved in the previous locale.
            localize(windows.findTopComponent("ExplorerTopComponent"), "LBL_Applications", true);
            localize(windows.findTopComponent("VisualVMWelcome"), "LBL_Tab_Title", false);
        });
    }

    private static void localize(TopComponent tab, String key, boolean updateTooltip) {
        if (tab == null) return;
        String label = NbBundle.getMessage(tab.getClass(), key);
        tab.setName(label);
        if (updateTooltip) tab.setToolTipText(label);
    }
}
