// From kestrel-gnd (platform/quest), by its author; licensed GPL-2.0 here as part of Kepyur.
#pragma once
// PICO 4 direct Android surface layers, 2026-12-19.
#include <jni.h>

#include <memory>

namespace pico {

struct Input { float x=-1, y=-1, dx=0, dy=0; int keys=0; };
class XrScreen {
  public:
    XrScreen();
    ~XrScreen();   // on the thread that made it, attached to the JVM
    // OpenXR for the activity: false (logged) if it, or a surface swapchain, cannot be had.
    bool init(JavaVM* vm, jobject activity);
    // The two layers' Surfaces (global refs; picture 960 x 540 since v6, overlay 1280 x 840 since v7: a 120 px
// bottom band below the picture holds the readout and Stats; the picture is shifted down 5 deg since v8), made by init.
    jobject picture_surface() const;
    jobject overlay_surface() const;
    // One frame: the runtime's events, then the layers. False once the session is over (the user
    // quit the app) or failed. Sleeps 10 ms while the session is not running (Home, headset off).
    bool frame();
    void set_view(bool flip, float size_deg, float distance_m);
    void follow_video(int fps);
    // PICO 4 port v2: whether the runtime offers XR_FB_composition_layer_image_layout (layer-side flip).
    bool layout() const;
    Input input() const;

  private:
    struct Impl;
    std::unique_ptr<Impl> d_;
};

}  // namespace pico
