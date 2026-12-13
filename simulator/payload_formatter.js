/**
 * TTN uplink payload formatter for the simulated sensor.
 *
 * Paste this into the TTN Console:
 *   Applications > <your app> > Payload formatters > Uplink
 *   > Custom JavaScript formatter
 *
 * It decodes the five bytes produced by simulator/virtual_device.py:
 *
 *   byte 0-1   temperature, signed 16-bit, hundredths of a degree Celsius
 *   byte 2     relative humidity, unsigned 8-bit, whole per cent
 *   byte 3-4   battery voltage, unsigned 16-bit, millivolts
 *
 * Example: 09 1E 37 0E 42
 *   0x091E = 2334  -> 23.34 °C
 *   0x37   = 55    -> 55 %
 *   0x0E42 = 3650  -> 3650 mV
 */
function decodeUplink(input) {
  var bytes = input.bytes;

  if (bytes.length !== 5) {
    return {
      data: {},
      warnings: [],
      errors: ["expected 5 bytes, got " + bytes.length]
    };
  }

  // Two's complement: values above 0x7FFF represent negative temperatures.
  var rawTemperature = (bytes[0] << 8) | bytes[1];
  if (rawTemperature & 0x8000) {
    rawTemperature -= 0x10000;
  }

  var temperature = rawTemperature / 100;
  var humidity = bytes[2];
  var battery = (bytes[3] << 8) | bytes[4];

  var warnings = [];
  if (battery < 3200) {
    warnings.push("battery low: " + battery + " mV");
  }

  return {
    data: {
      temperature: temperature,   // °C
      humidity: humidity,         // %
      battery: battery,           // mV
      battery_percent: Math.max(0, Math.min(100,
        Math.round(((battery - 3000) / (3650 - 3000)) * 100)))
    },
    warnings: warnings,
    errors: []
  };
}

/**
 * Optional downlink encoder, used when a command is queued from AWS IoT Core.
 * Accepts { "interval": 60 } and encodes it as two big-endian bytes on FPort 2.
 */
function encodeDownlink(input) {
  var interval = input.data.interval || 60;
  return {
    bytes: [(interval >> 8) & 0xff, interval & 0xff],
    fPort: 2,
    warnings: [],
    errors: []
  };
}
