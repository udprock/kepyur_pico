// Kepyur PICO 4 port (unofficial fork of gilankpam/kepyur v0.1.0), SPDX-License-Identifier: GPL-2.0-only.
// Modified 2026-12-19..2026-12-26 for the PICO 4 port (see PICO.md and the changelog).
package com.kepyur.app

import kotlin.math.roundToInt

/** The Picture size slider: the picture's width in the view, 15-45 degrees in 1 degree steps (PICO 4 port v5
 *  lowered the bottom end from 30 to 15 because a smaller view is visibly sharper there; v6 capped the top at
 *  45, with the picture texture at 960x540 so even 45 deg stays crisp). */
const val SIZE_STEPS = 30
const val SIZE_MIN = 15
fun sizeAt(step: Int): Int = SIZE_MIN + step.coerceIn(0, SIZE_STEPS)
fun sizeStep(deg: Int): Int = (deg - SIZE_MIN).coerceIn(0, SIZE_STEPS)

/** The Distance slider: 0.5-5 m in 0.1 m steps; its position <-> cm. */
const val DISTANCE_STEPS = 45
fun distanceAt(step: Int): Int = 50 + 10 * step.coerceIn(0, DISTANCE_STEPS)
fun distanceStep(cm: Int): Int = ((cm - 50) / 10).coerceIn(0, DISTANCE_STEPS)

/** The camera's rate for the headset's refresh: while a picture is coming, else 0 (nothing to follow). */
fun videoFps(rs: RadioStatus): Int = rs.watch?.takeIf { it.locked && it.fps > 0 }?.fps?.roundToInt() ?: 0

/** The Quest's menu window went: `panelShown` after it. Closed by the user on the start screen ([held]) it counts
 *  as still shown, so the next status does not reopen it; closed by the app ([shown] already false) nothing
 *  changes, as [held] is the last render's and may be stale. */
fun panelAfterMenuClosed(shown: Boolean, held: Boolean): Boolean = shown && held

/** What the Quest's Settings adds: its section is shown only when these are given. */
class QuestOptions(val passthroughAvailable: Boolean, val statsOn: Boolean, val onStats: (Boolean) -> Unit)
