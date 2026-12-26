// From kestrel-gnd (platform/quest), by its author; licensed GPL-2.0 here as part of Kepyur.
#include "pico/xr_screen.hpp"

#include <EGL/egl.h>
#include <GLES3/gl3.h>
#include <android/log.h>
#include <unistd.h>
#define XR_USE_PLATFORM_ANDROID
#define XR_USE_GRAPHICS_API_OPENGL_ES
#include <openxr/openxr.h>
#include <openxr/openxr_platform.h>

#include <algorithm>
#include <atomic>
#include <cstdio>
#include <cstring>
#include <vector>

#include "quest/refresh_rate.hpp"
#include "quest/view_size.hpp"

// PICO 4 adaptation, 2026-12-19. Keep decoding separate from the OpenXR render loop.
#define LOG(...) __android_log_print(ANDROID_LOG_INFO, "KepyurPico", __VA_ARGS__)
namespace pico {
using quest::RefreshHold;
using quest::refresh_for;
using quest::quads;
using quest::Quads;
namespace {
bool ok(XrResult r, const char* what) {
    if (XR_SUCCEEDED(r)) return true;
    LOG("xr: %s failed: %d", what, int(r));
    return false;
}
// PICO 4 port v6 (0.1.0-pico.6): the picture swapchain is 960x540 (was 1920x1080). The analog source is
// 720x484 (NTSC) / 720x576 (PAL), so 1920x1080 was only upsampled, and on the 45 deg quad (and anything
// smaller) 960 px gives ~21 px/deg, close to the eye buffer, instead of being minified 2-3x by the compositor.
// The receiver (front_buffer.h) draws at the window's own size (eglQuerySurface), so it follows this size.
constexpr int32_t kW = 960, kH = 540;
// PICO 4 port v4: the settings overlay is 1280x720 (was 1920x1080), ~22-26 px per degree on its 33.75 deg tall
// quad, so text and 1 px strokes are no longer minified 2-2.8x by the compositor and look crisp.
// PICO 4 port v7 (0.1.0-pico.7): the overlay texture is now 1280x840. Its top 720 rows (the 4:3 960x720 region,
// centred) cover the picture exactly; the bottom 120 rows are a band BELOW the picture where the UI puts the link
// readout, so it no longer sits on top of the video's own OSD. PicoActivity's W/H must match kOvW/kOvH.
constexpr int32_t kOvW = 1280, kOvH = 840;
// PICO 4 port v7: the picture is lowered by this many degrees (head-locked; it sat too high in the view).
// v8 (0.1.0-pico.8): 10 deg was a bit too low for the user; 5 deg is enough.
constexpr float kTiltDeg = 5.f;
constexpr float kRad = 3.14159265f / 180.f;
// Hit-test the right controller's local -Z ray against the VIEW-space overlay, centred at [cy] on the plane.
constexpr XrVector2f hit(XrVector3f p, XrQuaternionf q, float distance, float width, float height, float cy = 0.f) {
    constexpr XrVector2f miss{-1.f,-1.f};
    const float dz=2*(q.x*q.x+q.y*q.y)-1;
    if (dz>=-0.01f || width<=0 || height<=0) return miss;
    const float u=(-distance-p.z)/dz;
    if (u<=0) return miss;
    float x=0.5f+(p.x-2*u*(q.x*q.z+q.w*q.y))/width;
    float y=0.5f-(p.y-2*u*(q.y*q.z-q.w*q.x)-cy)/height;
    return (x>=0 && x<=1 && y>=0 && y<=1) ? XrVector2f{x,y} : miss;
}
constexpr XrQuaternionf front{0,0,0,1};
static_assert(hit({},front,1,2,1).x==.5f && hit({},front,1,2,1).y==.5f);
static_assert(hit({1,.5f,0},front,1,2,1).y==0 && hit({1,.5f,0},front,1,2,1).x==1);
static_assert(hit({0,0,-2},front,1,2,1).x<0);
static_assert(hit({1.1f,0,0},front,1,2,1).x<0);
static_assert(hit({},{0,1,0,0},1,2,1).x<0);
static_assert(hit({},{.1f,0,0,.9949874f},1,2,1).y<.5f);
// PICO 4 port v7: where the two layers sit for a view angle and distance (metres, VIEW space, plane z = -distance).
// The picture quad is quads()' 4:3 one, moved down by kTiltDeg; the overlay quad is ov_w wide and kOvH/kOvW tall
// with its top edge on the picture's top edge, so the UI's top 720 rows cover the picture exactly.
struct LayerFit { float shift, ovH, ovCy; };
inline LayerFit layer_fit(float size_deg, float distance) {
    const Quads q = quads(size_deg, distance);
    const float shift = distance * std::tan(kTiltDeg * kRad);
    const float ovH = q.ov_w * float(kOvH) / float(kOvW);
    return {shift, ovH, -shift + q.pic_h * 0.5f - ovH * 0.5f};
}
}  // namespace

struct XrScreen::Impl {
    JavaVM* vm = nullptr;
    XrInstance instance = XR_NULL_HANDLE;
    XrSystemId system = XR_NULL_SYSTEM_ID;
    XrSession session = XR_NULL_HANDLE;
    XrSpace view = XR_NULL_HANDLE;
    XrSessionState state = XR_SESSION_STATE_UNKNOWN;
    bool running = false, exiting = false;
    EGLDisplay egl_display = EGL_NO_DISPLAY;
    EGLConfig egl_config = nullptr;
    EGLContext egl_context = EGL_NO_CONTEXT;
    EGLSurface egl_surface = EGL_NO_SURFACE;
    XrSwapchain picture = XR_NULL_HANDLE, overlay = XR_NULL_HANDLE;
    jobject picture_surface = nullptr, overlay_surface = nullptr;   // global refs
    // The refresh rates the runtime offers (XR_FB_display_refresh_rate; none: it cannot be asked)
    // and the one last asked for.
    std::vector<float> rates;
    RefreshHold hold;
    PFN_xrRequestDisplayRefreshRateFB request_rate = nullptr;
    PFN_xrPerfSettingsSetPerformanceLevelEXT set_perf = nullptr;   // null: XR_EXT_performance_settings not offered
    uint64_t frames = 0, rendered = 0;
    // From other threads.
    std::atomic<float> view_size{40}, view_distance{1};
    std::atomic<int> video_fps{0};
    std::atomic<bool> flip_image{true};
    bool layout=false, pico_profile=false, attached=false;
    XrActionSet actions{};
    XrAction select{}, back{}, options{}, channels{}, stick{}, aim{}, trigger{};
    XrSpace aimSpace{};
    Input input{};
    void controls(XrTime t);
    bool make_egl();
    bool make_session();
    bool make_surfaces(JNIEnv* env);
    void make_actions();
    void handle_events();
};

XrScreen::XrScreen() : d_(new Impl) {}

XrScreen::~XrScreen() {
    Impl& d = *d_;
    JNIEnv* env = nullptr;
    if (d.vm && d.vm->GetEnv((void**)&env, JNI_VERSION_1_6) == JNI_OK) {
        if (d.picture_surface) env->DeleteGlobalRef(d.picture_surface);
        if (d.overlay_surface) env->DeleteGlobalRef(d.overlay_surface);
    }
    if (d.aimSpace) xrDestroySpace(d.aimSpace);
    if (d.picture) xrDestroySwapchain(d.picture);
    if (d.overlay) xrDestroySwapchain(d.overlay);
    if (d.actions) xrDestroyActionSet(d.actions);
    if (d.view) xrDestroySpace(d.view);
    if (d.session) xrDestroySession(d.session);
    if (d.instance) xrDestroyInstance(d.instance);
    if (d.egl_display != EGL_NO_DISPLAY) {
        eglMakeCurrent(d.egl_display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
        if (d.egl_surface != EGL_NO_SURFACE) eglDestroySurface(d.egl_display, d.egl_surface);
        if (d.egl_context != EGL_NO_CONTEXT) eglDestroyContext(d.egl_display, d.egl_context);
        eglTerminate(d.egl_display);
    }
}

// The session needs a GLES binding, though nothing of ours draws: both layers are surfaces.
bool XrScreen::Impl::make_egl() {
    egl_display = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    if (!eglInitialize(egl_display, nullptr, nullptr)) return false;
    const EGLint attrs[] = {EGL_RENDERABLE_TYPE, EGL_OPENGL_ES3_BIT, EGL_SURFACE_TYPE, EGL_PBUFFER_BIT,
                            EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_ALPHA_SIZE, 8, EGL_NONE};
    EGLint n = 0;
    if (!eglChooseConfig(egl_display, attrs, &egl_config, 1, &n) || n < 1) return false;
    const EGLint ctx[] = {EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE};
    egl_context = eglCreateContext(egl_display, egl_config, EGL_NO_CONTEXT, ctx);
    const EGLint pb[] = {EGL_WIDTH, 16, EGL_HEIGHT, 16, EGL_NONE};
    egl_surface = eglCreatePbufferSurface(egl_display, egl_config, pb);
    return egl_context != EGL_NO_CONTEXT && egl_surface != EGL_NO_SURFACE &&
           eglMakeCurrent(egl_display, egl_surface, egl_surface, egl_context);
}

bool XrScreen::init(JavaVM* vm, jobject activity) {
    Impl& d = *d_;
    d.vm = vm;
    JNIEnv* env = nullptr;
    if (vm->GetEnv((void**)&env, JNI_VERSION_1_6) != JNI_OK) { LOG("xr: init off the JVM"); return false; }
    PFN_xrInitializeLoaderKHR init_loader = nullptr;
    xrGetInstanceProcAddr(XR_NULL_HANDLE, "xrInitializeLoaderKHR", (PFN_xrVoidFunction*)&init_loader);
    if (!init_loader) { LOG("xr: no xrInitializeLoaderKHR"); return false; }
    XrLoaderInitInfoAndroidKHR li{XR_TYPE_LOADER_INIT_INFO_ANDROID_KHR};
    li.applicationVM = vm;
    li.applicationContext = activity;
    if (!ok(init_loader((const XrLoaderInitInfoBaseHeaderKHR*)&li), "loader init")) return false;

    uint32_t n_ext = 0;
    xrEnumerateInstanceExtensionProperties(nullptr, 0, &n_ext, nullptr);
    std::vector<XrExtensionProperties> have(n_ext, XrExtensionProperties{XR_TYPE_EXTENSION_PROPERTIES});
    xrEnumerateInstanceExtensionProperties(nullptr, n_ext, &n_ext, have.data());
    auto has = [&](const char* name) {
        return std::any_of(have.begin(), have.end(), [&](const auto& e) { return !strcmp(e.extensionName, name); });
    };
    if (!has(XR_KHR_ANDROID_SURFACE_SWAPCHAIN_EXTENSION_NAME)) {
        LOG("xr: XR_KHR_android_surface_swapchain required. Try the 2D APK.");
        return false;
    }
    std::vector<const char*> exts={XR_KHR_ANDROID_CREATE_INSTANCE_EXTENSION_NAME,
        XR_KHR_OPENGL_ES_ENABLE_EXTENSION_NAME,XR_KHR_ANDROID_SURFACE_SWAPCHAIN_EXTENSION_NAME};
    if ((d.layout=has(XR_FB_COMPOSITION_LAYER_IMAGE_LAYOUT_EXTENSION_NAME)))
        exts.push_back(XR_FB_COMPOSITION_LAYER_IMAGE_LAYOUT_EXTENSION_NAME);
    if ((d.pico_profile=has(XR_BD_CONTROLLER_INTERACTION_EXTENSION_NAME)))
        exts.push_back(XR_BD_CONTROLLER_INTERACTION_EXTENSION_NAME);
    LOG("xr: layout %d PICO interaction %d",d.layout,d.pico_profile);
    const bool rate_ext = has(XR_FB_DISPLAY_REFRESH_RATE_EXTENSION_NAME);
    if (rate_ext) exts.push_back(XR_FB_DISPLAY_REFRESH_RATE_EXTENSION_NAME);
    const bool perf_ext = has(XR_EXT_PERFORMANCE_SETTINGS_EXTENSION_NAME);
    if (perf_ext) exts.push_back(XR_EXT_PERFORMANCE_SETTINGS_EXTENSION_NAME);
    XrInstanceCreateInfoAndroidKHR ai{XR_TYPE_INSTANCE_CREATE_INFO_ANDROID_KHR};
    ai.applicationVM = vm;
    ai.applicationActivity = activity;
    XrInstanceCreateInfo ci{XR_TYPE_INSTANCE_CREATE_INFO};
    ci.next = &ai;
    strcpy(ci.applicationInfo.applicationName, "Kepyur");
    strcpy(ci.applicationInfo.engineName, "kepyur");
    ci.applicationInfo.apiVersion = XR_API_VERSION_1_0;
    ci.enabledExtensionCount = uint32_t(exts.size());
    ci.enabledExtensionNames = exts.data();
    if (!ok(xrCreateInstance(&ci, &d.instance), "create instance")) return false;
    if (perf_ext)
        xrGetInstanceProcAddr(d.instance, "xrPerfSettingsSetPerformanceLevelEXT", (PFN_xrVoidFunction*)&d.set_perf);
    LOG("xr: cpu level request %s", d.set_perf ? "available" : "NOT available");
    XrSystemGetInfo si{XR_TYPE_SYSTEM_GET_INFO};
    si.formFactor = XR_FORM_FACTOR_HEAD_MOUNTED_DISPLAY;
    if (!ok(xrGetSystem(d.instance, &si, &d.system), "get system")) return false;
    if (!d.make_egl()) { LOG("xr: no EGL context"); return false; }
    if (!d.make_session()) return false;
    if (!d.make_surfaces(env)) return false;
    d.make_actions();
    if (rate_ext) {
        PFN_xrEnumerateDisplayRefreshRatesFB list = nullptr;
        xrGetInstanceProcAddr(d.instance, "xrEnumerateDisplayRefreshRatesFB", (PFN_xrVoidFunction*)&list);
        xrGetInstanceProcAddr(d.instance, "xrRequestDisplayRefreshRateFB", (PFN_xrVoidFunction*)&d.request_rate);
        uint32_t n = 0;
        if (list && d.request_rate && XR_SUCCEEDED(list(d.session, 0, &n, nullptr))) {
            d.rates.resize(n);
            if (!ok(list(d.session, n, &n, d.rates.data()), "refresh rates")) d.rates.clear();
        }
    }
    char offered[128] = "";
    for (size_t i = 0, at = 0; i < d.rates.size() && at < sizeof offered; ++i)
        at += size_t(snprintf(offered + at, sizeof offered - at, " %.2f", d.rates[i]));
    LOG("xr: refresh rates offered:%s", d.rates.empty() ? " none (the headset's own is kept)" : offered);
    return true;
}

bool XrScreen::Impl::make_session() {
    PFN_xrGetOpenGLESGraphicsRequirementsKHR reqs_fn = nullptr;
    xrGetInstanceProcAddr(instance, "xrGetOpenGLESGraphicsRequirementsKHR", (PFN_xrVoidFunction*)&reqs_fn);
    XrGraphicsRequirementsOpenGLESKHR reqs{XR_TYPE_GRAPHICS_REQUIREMENTS_OPENGL_ES_KHR};
    if (!reqs_fn || !ok(reqs_fn(instance, system, &reqs), "GLES requirements")) return false;
    XrGraphicsBindingOpenGLESAndroidKHR gb{XR_TYPE_GRAPHICS_BINDING_OPENGL_ES_ANDROID_KHR};
    gb.display = egl_display;
    gb.config = egl_config;
    gb.context = egl_context;
    XrSessionCreateInfo sc{XR_TYPE_SESSION_CREATE_INFO};
    sc.next = &gb;
    sc.systemId = system;
    if (!ok(xrCreateSession(instance, &sc, &session), "create session")) return false;
    XrReferenceSpaceCreateInfo rs{XR_TYPE_REFERENCE_SPACE_CREATE_INFO};
    rs.referenceSpaceType = XR_REFERENCE_SPACE_TYPE_VIEW;
    rs.poseInReferenceSpace.orientation.w = 1;
    return ok(xrCreateReferenceSpace(session, &rs, &view), "VIEW space");
}

bool XrScreen::Impl::make_surfaces(JNIEnv* env) {
    PFN_xrCreateSwapchainAndroidSurfaceKHR create = nullptr;
    xrGetInstanceProcAddr(instance, "xrCreateSwapchainAndroidSurfaceKHR", (PFN_xrVoidFunction*)&create);
    if (!create) { LOG("xr: no xrCreateSwapchainAndroidSurfaceKHR"); return false; }
    // KHR surface swapchains use only width and height. The producer chooses the format.
    XrSwapchainCreateInfo ci{XR_TYPE_SWAPCHAIN_CREATE_INFO};
    // PICO 4 port v2 (P0-2): a stricter runtime may reject the zeroed fields (format/sampleCount) that
    // Meta's runtime accepted. If the plain call fails, try once more with every field filled in.
    XrSwapchainCreateInfo full{XR_TYPE_SWAPCHAIN_CREATE_INFO};
    full.faceCount = 1;
    full.arraySize = 1;
    full.mipCount = 1;
    full.sampleCount = 1;
    full.format = GL_RGBA8;
    full.usageFlags = XR_SWAPCHAIN_USAGE_COLOR_ATTACHMENT_BIT | XR_SWAPCHAIN_USAGE_SAMPLED_BIT;
    static bool plain_worked = true;   // once the plain form is refused, go straight to the full form next time
    // PICO 4 port v4: each layer gets its own size (picture 1920x1080, overlay 1280x720).
    const auto make = [&](XrSwapchain& chain, jobject& global, const char* which, int32_t width, int32_t height) {
        ci.width = width;
        ci.height = height;
        full.width = width;
        full.height = height;
        jobject surface = nullptr;
        XrResult r = XR_ERROR_RUNTIME_FAILURE;
        if (plain_worked) {
            r = create(session, &ci, &chain, &surface);
            if (XR_SUCCEEDED(r) && surface) {
                LOG("xr: %s surface swapchain ok (width/height only)", which);
            } else {
                plain_worked = false;
                LOG("xr: %s surface swapchain failed: %d, retrying with explicit format", which, int(r));
            }
        }
        if (!plain_worked) {
            if (chain) { xrDestroySwapchain(chain); chain = XR_NULL_HANDLE; }
            surface = nullptr;
            r = create(session, &full, &chain, &surface);
            if (XR_FAILED(r) || !surface) {
                LOG("xr: %s surface swapchain failed again: %d", which, int(r));
                return false;
            }
            LOG("xr: %s surface swapchain ok (GL_RGBA8, sampleCount 1)", which);
        }
        // Meta's runtime returns a global reference it owns (deleting it as local aborts ART, 2026-11-30):
        // ours is a reference of our own.
        global = env->NewGlobalRef(surface);
        return global != nullptr;
    };
    return make(picture, picture_surface, "picture", kW, kH)
        && make(overlay, overlay_surface, "overlay", kOvW, kOvH);
}

void XrScreen::Impl::make_actions() {
    XrActionSetCreateInfo ac{XR_TYPE_ACTION_SET_CREATE_INFO};
    strcpy(ac.actionSetName,"receiver"); strcpy(ac.localizedActionSetName,"Receiver");
    if (!ok(xrCreateActionSet(instance,&ac,&actions),"action set")) return;
    auto add=[&](XrAction& a,const char* name,XrActionType type=XR_ACTION_TYPE_BOOLEAN_INPUT) {
        XrActionCreateInfo i{XR_TYPE_ACTION_CREATE_INFO};
        strcpy(i.actionName,name); strcpy(i.localizedActionName,name); i.actionType=type;
        return ok(xrCreateAction(actions,&i,&a),name);
    };
    if (!add(select,"select") || !add(back,"back") || !add(options,"settings") ||
        !add(channels,"channels") || !add(stick,"stick",XR_ACTION_TYPE_VECTOR2F_INPUT) ||
        !add(aim,"aim",XR_ACTION_TYPE_POSE_INPUT) || !add(trigger,"trigger",XR_ACTION_TYPE_FLOAT_INPUT)) return;
    auto path=[&](const char* s){ XrPath p{}; xrStringToPath(instance,s,&p); return p; };
    auto suggest=[&](const char* profile,bool simple) {
        std::vector<XrActionSuggestedBinding> b{{aim,path("/user/hand/right/input/aim/pose")}};
        if (simple) {
            b.push_back({select,path("/user/hand/right/input/select/click")});
            b.push_back({back,path("/user/hand/right/input/menu/click")});
        } else {
            b.push_back({select,path("/user/hand/right/input/a/click")});
            b.push_back({back,path("/user/hand/right/input/b/click")});
            b.push_back({options,path("/user/hand/left/input/x/click")});
            b.push_back({channels,path("/user/hand/left/input/y/click")});
            b.push_back({stick,path("/user/hand/right/input/thumbstick")});
            b.push_back({trigger,path("/user/hand/right/input/trigger/value")});
        }
        XrInteractionProfileSuggestedBinding sb{XR_TYPE_INTERACTION_PROFILE_SUGGESTED_BINDING};
        sb.interactionProfile=path(profile); sb.suggestedBindings=b.data();
        sb.countSuggestedBindings=uint32_t(b.size());
        ok(xrSuggestInteractionProfileBindings(instance,&sb),profile);
    };
    if (pico_profile) suggest("/interaction_profiles/bytedance/pico4_controller",false);
    suggest("/interaction_profiles/oculus/touch_controller",false);
    suggest("/interaction_profiles/khr/simple_controller",true);
    XrSessionActionSetsAttachInfo at{XR_TYPE_SESSION_ACTION_SETS_ATTACH_INFO};
    at.countActionSets=1; at.actionSets=&actions;
    if (!(attached=ok(xrAttachSessionActionSets(session,&at),"attach actions"))) return;
    XrActionSpaceCreateInfo sp{XR_TYPE_ACTION_SPACE_CREATE_INFO};
    sp.action=aim; sp.poseInActionSpace.orientation.w=1;
    ok(xrCreateActionSpace(session,&sp,&aimSpace),"aim space");
}

void XrScreen::Impl::controls(XrTime t) {
    input={};
    if (!attached || state!=XR_SESSION_STATE_FOCUSED) return;
    XrActiveActionSet active{actions,XR_NULL_PATH};
    XrActionsSyncInfo sync{XR_TYPE_ACTIONS_SYNC_INFO};
    sync.countActiveActionSets=1; sync.activeActionSets=&active;
    if (xrSyncActions(session,&sync)!=XR_SUCCESS) return;
    XrActionStateGetInfo g{XR_TYPE_ACTION_STATE_GET_INFO};
    auto down=[&](XrAction a) {
        XrActionStateBoolean v{XR_TYPE_ACTION_STATE_BOOLEAN}; g.action=a;
        return XR_SUCCEEDED(xrGetActionStateBoolean(session,&g,&v)) && v.isActive && v.currentState;
    };
    XrActionStateFloat ft{XR_TYPE_ACTION_STATE_FLOAT}; g.action=trigger;
    bool held=XR_SUCCEEDED(xrGetActionStateFloat(session,&g,&ft)) && ft.isActive && ft.currentState>0.56f;
    input.keys=((held||down(select))?1:0)|(down(back)?2:0)|(down(options)?4:0)|(down(channels)?8:0);
    XrActionStateVector2f axes{XR_TYPE_ACTION_STATE_VECTOR2F}; g.action=stick;
    if (XR_SUCCEEDED(xrGetActionStateVector2f(session,&g,&axes)) && axes.isActive) {
        input.dx=axes.currentState.x; input.dy=-axes.currentState.y;
    }
    XrSpaceLocation loc{XR_TYPE_SPACE_LOCATION};
    constexpr XrSpaceLocationFlags valid=XR_SPACE_LOCATION_POSITION_VALID_BIT|XR_SPACE_LOCATION_ORIENTATION_VALID_BIT;
    if (!aimSpace || XR_FAILED(xrLocateSpace(aimSpace,view,t,&loc)) || (loc.locationFlags&valid)!=valid) return;
    const float distance=view_distance;
    const auto size=quads(view_size,distance);
    const LayerFit fit=layer_fit(view_size,distance);
    auto uv=hit(loc.pose.position,loc.pose.orientation,distance,size.ov_w,fit.ovH,fit.ovCy);
    input.x=uv.x; input.y=uv.y;
}
Input XrScreen::input() const { return d_->input; }

jobject XrScreen::picture_surface() const { return d_->picture_surface; }
jobject XrScreen::overlay_surface() const { return d_->overlay_surface; }

void XrScreen::follow_video(int fps) { d_->video_fps = fps; }
// PICO 4 port v2 (P0-3): whether the runtime offered XR_FB_composition_layer_image_layout. False: the layer
// cannot be flipped by the compositor, and the picture has to be flipped by the receiver (setRowFlip) instead.
bool XrScreen::layout() const { return d_->layout; }
void XrScreen::set_view(bool flip,float size_deg,float distance_m) {
    d_->flip_image=flip;
    // PICO 4 port v6: lower bound 15 deg, upper bound 45 deg (a larger, head-locked panel was neither sharper nor
// more comfortable on PICO 4).
    d_->view_size=std::clamp(size_deg,15.f,45.f);
    d_->view_distance=std::clamp(distance_m,0.5f,5.f);
}

void XrScreen::Impl::handle_events() {
    XrEventDataBuffer e{XR_TYPE_EVENT_DATA_BUFFER};
    while (xrPollEvent(instance, &e) == XR_SUCCESS) {
        if (e.type == XR_TYPE_EVENT_DATA_SESSION_STATE_CHANGED) {
            state = reinterpret_cast<XrEventDataSessionStateChanged&>(e).state;
            LOG("xr: session state %d", int(state));
            if (state == XR_SESSION_STATE_READY) {
                XrSessionBeginInfo bi{XR_TYPE_SESSION_BEGIN_INFO};
                bi.primaryViewConfigurationType = XR_VIEW_CONFIGURATION_TYPE_PRIMARY_STEREO;
                running = ok(xrBeginSession(session, &bi), "begin session");
                hold = {};   // a session begun again is asked again
                if (!running) exiting=true;
                if (running && set_perf)
                    ok(set_perf(session, XR_PERF_SETTINGS_DOMAIN_CPU_EXT, XR_PERF_SETTINGS_LEVEL_SUSTAINED_HIGH_EXT),
                       "cpu level sustained high");
            } else if (state == XR_SESSION_STATE_STOPPING) {
                xrEndSession(session);
                running = false;
            } else if (state == XR_SESSION_STATE_EXITING || state == XR_SESSION_STATE_LOSS_PENDING) {
                exiting = true;
            }
        } else if (e.type == XR_TYPE_EVENT_DATA_INSTANCE_LOSS_PENDING) {
            exiting = true;
        } else if (e.type == XR_TYPE_EVENT_DATA_DISPLAY_REFRESH_RATE_CHANGED_FB) {
            const auto& c = reinterpret_cast<XrEventDataDisplayRefreshRateChangedFB&>(e);
            LOG("xr: refresh %.2f -> %.2f Hz", c.fromDisplayRefreshRate, c.toDisplayRefreshRate);
        }
        e = XrEventDataBuffer{XR_TYPE_EVENT_DATA_BUFFER};
    }
}

bool XrScreen::frame() {
    Impl& d = *d_;
    if (!d.session) return false;
    d.handle_events();
    if (d.exiting) return false;
    if (!d.running) { d.input={}; usleep(10000); return true; }
    XrFrameWaitInfo wi{XR_TYPE_FRAME_WAIT_INFO};
    XrFrameState fs{XR_TYPE_FRAME_STATE};
    if (!ok(xrWaitFrame(d.session, &wi, &fs), "wait frame")) return false;
    const float period_ms = float(fs.predictedDisplayPeriod) * 1e-6f;
    XrFrameBeginInfo bi{XR_TYPE_FRAME_BEGIN_INFO};
    if (!ok(xrBeginFrame(d.session, &bi), "begin frame")) return false;

    const int fps = d.video_fps;
    // asked once: a refusal is logged, not repeated every frame
    const float want = d.hold.next(refresh_for(d.rates, fps), double(fs.predictedDisplayTime) * 1e-9);
    if (want > 0 && d.request_rate) {
        LOG("xr: refresh %.2f Hz asked for the video's %d fps", want, fps);
        ok(d.request_rate(d.session, want), "refresh rate request");
    }

    const float distance = d.view_distance;
    const Quads q = quads(d.view_size, distance);
    const LayerFit fit = layer_fit(d.view_size, distance);
    XrPosef pose{};
    pose.orientation.w = 1;
    pose.position.y = -fit.shift;   // v7: picture lowered by kTiltDeg
    pose.position.z = -distance;
    // A producer's surface holds its rows top down; the compositor reads them bottom up.
    XrCompositionLayerImageLayoutFB flip{XR_TYPE_COMPOSITION_LAYER_IMAGE_LAYOUT_FB};
    flip.flags = XR_COMPOSITION_LAYER_IMAGE_LAYOUT_VERTICAL_FLIP_BIT_FB;
    XrCompositionLayerQuad picture{XR_TYPE_COMPOSITION_LAYER_QUAD};
    picture.next = d.layout && d.flip_image ? &flip : nullptr;
    picture.space = d.view;
    picture.eyeVisibility = XR_EYE_VISIBILITY_BOTH;
    picture.subImage.swapchain = d.picture;
    picture.subImage.imageRect = {{0, 0}, {kW, kH}};
    picture.pose = pose;
    picture.size = {q.pic_w, q.pic_h};
    XrCompositionLayerQuad overlay = picture;
    // Android's composition is premultiplied: no UNPREMULTIPLIED bit.
    overlay.layerFlags = XR_COMPOSITION_LAYER_BLEND_TEXTURE_SOURCE_ALPHA_BIT;
    overlay.subImage.swapchain = d.overlay;
    overlay.subImage.imageRect = {{0, 0}, {kOvW, kOvH}};
    overlay.pose.position.y = fit.ovCy;   // v7: overlay top edge on the picture's top edge; band below it
    overlay.size = {q.ov_w, fit.ovH};

    d.controls(fs.predictedDisplayTime);
    const XrCompositionLayerBaseHeader* layers[3];
    uint32_t count = 0;
    if (fs.shouldRender) {

        layers[count++] = (XrCompositionLayerBaseHeader*)&picture;
        layers[count++] = (XrCompositionLayerBaseHeader*)&overlay;
        ++d.rendered;
    }
    XrFrameEndInfo ei{XR_TYPE_FRAME_END_INFO};
    ei.displayTime = fs.predictedDisplayTime;
    ei.environmentBlendMode = XR_ENVIRONMENT_BLEND_MODE_OPAQUE;
    ei.layerCount = count;
    ei.layers = layers;
    if (++d.frames % 360 == 1)
        LOG("xr: frame %llu, rendered %llu, layers %u, picture %.0f° at %.1f m, %.2f Hz",
            (unsigned long long)d.frames, (unsigned long long)d.rendered, count, double(d.view_size), double(distance),
            period_ms > 0 ? double(1000 / period_ms) : 0.0);
    return ok(xrEndFrame(d.session, &ei), "end frame");
}

}  // namespace pico
