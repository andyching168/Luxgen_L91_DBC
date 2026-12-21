// Minimal reader for the ESP32 CAN2 vehicle-state stream (see PROTOCOL.md).
//
// Gradle (settings: maven("https://jitpack.io")):
//   implementation("com.github.mik3y:usb-serial-for-android:<latest 3.x>")
//
// AndroidManifest.xml, on the activity that should open when the ESP32 is plugged in:
//   <intent-filter>
//     <action android:name="android.hardware.usb.action.USB_DEVICE_ATTACHED" />
//   </intent-filter>
//   <meta-data android:name="android.hardware.usb.action.USB_DEVICE_ATTACHED"
//              android:resource="@xml/device_filter" />
// res/xml/device_filter.xml:
//   <resources><usb-device vendor-id="12346" product-id="4097" /></resources>
//   (0x303A = 12346, 0x1001 = 4097). Launching via this filter grants USB permission;
//   tick "use by default" once and it won't ask again.
package com.example.luxgen

import android.content.Context
import android.hardware.usb.UsbManager
import com.hoho.android.usbserial.driver.CdcAcmSerialDriver
import com.hoho.android.usbserial.driver.ProbeTable
import com.hoho.android.usbserial.driver.UsbSerialPort
import com.hoho.android.usbserial.driver.UsbSerialProber
import com.hoho.android.usbserial.util.SerialInputOutputManager
import org.json.JSONObject

data class ClimateState(
    val tempC: Int?,         // front set temperature; null = not available
    val mode: String,        // "face" "face+feet" "feet" "feet+defrost" "defrost" "?" "-"
    val fan: Int,            // 0 = climate off, -1 unknown
    val intake: String,      // "recirc" "fresh" "?" "-"
)

data class VehicleState(
    val doorFl: Int, val doorFr: Int, val doorRl: Int, val doorRr: Int, val tailgate: Int,
    val locked: Int,       // 1 locked, 0 unlocked, -1 unknown (older firmware or not received)
    val gear: String,      // "P" "R" "N" "D", "?" = not received, "-" = unmapped code
    val gearRaw: Int,
    val brake: Int,        // 1 pressed, 0 released, -1 unknown
    val rpm: Int,          // -1 unknown
    val speedKmh: Double,  // -1.0 unknown; cluster reads ~1 km/h (5-8 %) higher at low speed
    val odoKm: Long,       // odometer, km; -1 unknown
    val turn: String,      // "L" "R" "H" (hazard) "" (off) — use this for Side View+
    val stalkL: Int, val stalkR: Int,   // turn stalk, steady
    val blinkL: Int, val blinkR: Int,   // indicator lamps, flashing
    val lightPos: Int, val lightLow: Int, val lightHigh: Int,
    val steerDeg: Double?,   // right positive; null = not valid yet (start-up until ~5 km/h, ACC)
    val steerRaw: Int,
    val yawDegS: Double?,    // turning right positive; null = not available
) {
    val anyDoorOpen get() = listOf(doorFl, doorFr, doorRl, doorRr, tailgate).any { it == 1 }
    val inReverse get() = gear == "R"
}

/** Smart-key body requests the ESP32 can replay on CAN2 0x415 (see PROTOCOL.md). */
enum class BodyRequest(val cmd: String, val wire: String) {
    LOCK("KL", "lock"), UNLOCK("KU", "unlock"),
    SLIDE_LEFT("KA", "slide_l"), SLIDE_RIGHT("KB", "slide_r"),   // each press toggles open/close
}

/** Answer to a [BodyRequest]: ok = sent to the car; why = "moving" "too_soon" "busy" "fault" "can". */
data class BodyResult(val request: BodyRequest?, val ok: Boolean, val why: String?)

class VehicleSerial(
    private val context: Context,
    private val onState: (VehicleState) -> Unit,
    private val onClimate: (ClimateState) -> Unit = {},
    private val onBodyResult: (BodyResult) -> Unit = {},
    private val onError: (Exception) -> Unit = {},
) : SerialInputOutputManager.Listener {

    private var port: UsbSerialPort? = null
    private var io: SerialInputOutputManager? = null
    private val buf = StringBuilder()

    /** Returns false if the ESP32 isn't attached or USB permission isn't granted yet. */
    fun start(): Boolean {
        val usb = context.getSystemService(Context.USB_SERVICE) as UsbManager
        // ESP32-S3 VID/PID isn't in the library's default table: map it to CDC-ACM.
        val table = ProbeTable().addProduct(0x303A, 0x1001, CdcAcmSerialDriver::class.java)
        val driver = UsbSerialProber(table).findAllDrivers(usb).firstOrNull() ?: return false
        if (!usb.hasPermission(driver.device)) return false
        val conn = usb.openDevice(driver.device) ?: return false
        val p = driver.ports[0]
        p.open(conn)
        p.setParameters(115200, 8, UsbSerialPort.STOPBITS_1, UsbSerialPort.PARITY_NONE)
        p.dtr = true                       // ESP32 only sends while DTR is set
        port = p
        io = SerialInputOutputManager(p, this).also { it.start() }
        runCatching { p.write("H\r".toByteArray(), 200) }   // ask for the climate line once
        return true
    }

    /**
     * Ask the ESP32 to lock, unlock or toggle a sliding door. The answer arrives in
     * onBodyResult; the actual result shows up in VehicleState (locked / doorRl / doorRr).
     * The ESP32 refuses while the car is moving and allows one request every 2 s.
     * Gate this behind your own app-level authentication: the ESP32 trusts the USB host.
     */
    fun send(request: BodyRequest): Boolean =
        runCatching { port?.write("${request.cmd}\r".toByteArray(), 200) != null }.getOrDefault(false)

    /** Clear a latched transmit fault (after a CAN error the ESP32 refuses until this). */
    fun clearBodyFault(): Boolean =
        runCatching { port?.write("K0\r".toByteArray(), 200) != null }.getOrDefault(false)

    fun stop() {
        io?.stop(); io = null
        runCatching { port?.close() }; port = null
    }

    override fun onNewData(data: ByteArray) {
        buf.append(String(data, Charsets.UTF_8))
        while (true) {
            val nl = buf.indexOf("\n")
            if (nl < 0) break
            val line = buf.substring(0, nl).trim()
            buf.delete(0, nl + 1)
            if (line.startsWith("{")) parse(line)
        }
        if (buf.length > 4096) buf.clear()  // garbage guard
    }

    override fun onRunError(e: Exception) = onError(e)

    private fun parse(line: String) = runCatching {
        val j = JSONObject(line)
        j.optJSONObject("hvac")?.let { h ->
            onClimate(ClimateState(
                if (h.isNull("temp")) null else h.optInt("temp"),
                h.optString("mode", "?"), h.optInt("fan", -1), h.optString("intake", "?"),
            ))
            return@runCatching
        }
        j.optJSONObject("kreq")?.let { k ->
            val cmd = k.optString("cmd")
            onBodyResult(BodyResult(
                BodyRequest.values().firstOrNull { it.wire == cmd },
                k.optInt("ok", 0) == 1,
                if (k.has("why")) k.optString("why") else null,
            ))
            return@runCatching
        }
        val d = j.getJSONObject("door")
        onState(VehicleState(
            d.optInt("fl", -1), d.optInt("fr", -1), d.optInt("rl", -1), d.optInt("rr", -1),
            d.optInt("tg", -1), j.optInt("lock", -1), j.optString("gear", "?"), j.optInt("gear_raw", -1),
            j.optInt("brake", -1), j.optInt("rpm", -1), j.optDouble("speed", -1.0),
            j.optLong("odo", -1L),
            j.optString("turn", ""),
            j.optJSONObject("stalk")?.optInt("l", -1) ?: -1,
            j.optJSONObject("stalk")?.optInt("r", -1) ?: -1,
            j.optJSONObject("blink")?.optInt("l", -1) ?: -1,
            j.optJSONObject("blink")?.optInt("r", -1) ?: -1,
            j.optJSONObject("light")?.optInt("pos", -1) ?: -1,
            j.optJSONObject("light")?.optInt("low", -1) ?: -1,
            j.optJSONObject("light")?.optInt("high", -1) ?: -1,
            if (!j.has("steer") || j.isNull("steer")) null else j.optDouble("steer"),
            j.optInt("steer_raw", -1),
            if (!j.has("yaw") || j.isNull("yaw")) null else j.optDouble("yaw"),
        ))
    }
}
