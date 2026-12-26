// PICO 4 JNI entry points, based on Kepyur v0.1.0, GPL-2.0. Modified 2026-12-19.
#include <android/log.h>
#include <jni.h>

#include <atomic>
#include <mutex>
#include <thread>

#include "pico/xr_screen.hpp"

#define LOG(...) __android_log_print(ANDROID_LOG_INFO, "kepyur", __VA_ARGS__)

namespace {
JavaVM* g_vm = nullptr;
jobject g_activity = nullptr;   // global ref, the XR thread's
std::thread g_thread;
std::atomic<bool> g_stop{false};
std::mutex g_m;                            // g_screen and the view it is given
pico::XrScreen* g_screen = nullptr;       // while the XR thread runs it
bool g_flip = true;
float g_view_deg = 40, g_view_m = 1;
int g_fps = 0;

void call(JNIEnv* env, const char* name, const char* sig, jobject a = nullptr, jobject b = nullptr) {
    jclass c = env->GetObjectClass(g_activity);
    jmethodID m = env->GetMethodID(c, name, sig);
    if (m) env->CallVoidMethod(g_activity, m, a, b);
    if (env->ExceptionCheck()) { env->ExceptionDescribe(); env->ExceptionClear(); }
    env->DeleteLocalRef(c);
}

void run() {
    JNIEnv* env = nullptr;
    if (g_vm->AttachCurrentThread(&env, nullptr) != JNI_OK) return;
    {
        pico::XrScreen screen;   // destroyed while still attached
        if (screen.init(g_vm, g_activity)) {
            {
                std::lock_guard<std::mutex> l(g_m);
                screen.set_view(g_flip, g_view_deg, g_view_m);
                screen.follow_video(g_fps);

                g_screen = &screen;
            }
            call(env, "onXrSurfaces", "(Landroid/view/Surface;Landroid/view/Surface;)V", screen.picture_surface(),
                 screen.overlay_surface());
            jclass cls=env->GetObjectClass(g_activity);
            jmethodID cb=env->GetMethodID(cls,"onXrInput","(FFFFI)V");
            env->DeleteLocalRef(cls);
            while (cb && !g_stop && screen.frame()) {
                auto s=screen.input();
                env->CallVoidMethod(g_activity,cb,s.x,s.y,s.dx,s.dy,(jint)s.keys);
                if (env->ExceptionCheck()) { env->ExceptionDescribe(); env->ExceptionClear(); break; }
            }
            std::lock_guard<std::mutex> l(g_m);
            g_screen = nullptr;
        } else {
            LOG("xr: no scene on this headset");
        }
    }
    if (!g_stop) call(env, "onXrEnded", "()V");   // over by itself: the activity goes
    env->DeleteGlobalRef(g_activity);
    g_activity = nullptr;
    g_vm->DetachCurrentThread();
}
}  // namespace

extern "C" {

JNIEXPORT jboolean JNICALL Java_com_kepyur_app_PicoXr_start(JNIEnv* env, jclass, jobject activity) {
    if (g_thread.joinable()) return JNI_FALSE;
    env->GetJavaVM(&g_vm);
    g_activity = env->NewGlobalRef(activity);
    g_stop = false;
    g_thread = std::thread(run);
    return JNI_TRUE;
}

JNIEXPORT void JNICALL Java_com_kepyur_app_PicoXr_stop(JNIEnv*, jclass) {
    g_stop = true;
    if (g_thread.joinable()) g_thread.join();
}

JNIEXPORT void JNICALL Java_com_kepyur_app_PicoXr_setView(JNIEnv*, jclass, jboolean flip, jfloat deg, jfloat m) {
    std::lock_guard<std::mutex> l(g_m);
    g_flip = flip;
    g_view_deg = deg;
    g_view_m = m;
    if (g_screen) g_screen->set_view(flip, deg, m);
}

JNIEXPORT void JNICALL Java_com_kepyur_app_PicoXr_followVideo(JNIEnv*, jclass, jint fps) {
    std::lock_guard<std::mutex> l(g_m);
    g_fps = fps;
    if (g_screen) g_screen->follow_video(fps);
}

// PICO 4 port v2 (P0-3): true while the runtime offers the layer-side flip (or before XR is up, when it is
// too early to know: assume it does). False -> the receiver library must flip the picture's rows instead.
JNIEXPORT jboolean JNICALL Java_com_kepyur_app_PicoXr_layout(JNIEnv*, jclass) {
    std::lock_guard<std::mutex> l(g_m);
    return (g_screen ? g_screen->layout() : true) ? JNI_TRUE : JNI_FALSE;
}

}  // extern "C"
