// T2, experiment 4 (docs/research/t2_soft_io.md): the I2C devices for sloputron's I2C setting.
//
// Teensy 4.1: pin 19 = SCL, pin 18 = SDA, wired to the iCEstick's Pmod J2 pins 1 and 2
// through 1 kOhm each. The Teensy's 22 kOhm pull-ups and the iCE40's raise the lines.
//
// A software I2C target, polled: no I2C hardware, so it can answer at any two addresses,
// misbehave on purpose and time every edge (ARM cycle counter, 1.67 ns at 600 MHz).
// Interrupts are off while it watches the bus; between 2 ms watches it serves USB.
//
//   0x50  24LC256 EEPROM: 32 KB, 64-byte pages, a 2-byte address first. A write starts at
//         its STOP and takes T_WR (default 5 ms, the chip's maximum); meanwhile the chip
//         ignores its address (NACK), so the master polls until it answers, as with the
//         real chip. Reads continue from the address counter.
//   0x76  BME280: 256 registers. The first byte written sets the register pointer
//         (further bytes are acknowledged and ignored); reads continue from it.
//         0xD0 (chip ID) = 0x60, every other register = its address XOR 0x5A.
//
// Optional clock stretching (s1): after a byte's ninth clock, with probability 1/4, hold
// SCL low for 1-40 us before the next byte (pseudo-random, the same sequence each reset).
//
// USB serial commands, one per line; each answers one line:
//   z       reset: EEPROM all 0xFF, counters and timings cleared       -> ok
//   w<us>   write time T_WR in us                                       -> ok
//   s<n>    stretching: 0 off, 1 on                                     -> ok
//   r       counters and the shortest timings seen (ns), as JSON
//   c<n>    CRC-32 of EEPROM bytes 0..n-1                               -> crc <hex>
//   d<a>,<n> EEPROM bytes a..a+n-1 in hex
#include <Arduino.h>

#define SCLM CORE_PIN19_BITMASK
#define SDAM CORE_PIN18_BITMASK
#define PSR  CORE_PIN19_PINREG      // pins 19 and 18 are both on GPIO6
#define GDIR CORE_PIN19_DDRREG
#define CYC  ARM_DWT_CYCCNT
// (pins 18 and 19 are GPIO_AD_B1_01 and _00: bits 17 and 16 of GPIO6)

static const uint8_t EE_ADDR = 0x50, BME_ADDR = 0x76;
// A write goes straight into ee[] as its bytes arrive, keeping each byte's old value in
// `backup`, so that the STOP costs nothing (at 1 MHz the next START comes 0.6 us later);
// a write that ends without a STOP is undone, as the real chip would never have made it.
static uint8_t ee[32768], backup[64];
static uint64_t latched;            // which bytes of the page the current write changed
static uint16_t ee_ptr, ee_page;
static bool ee_busy;
static uint32_t ee_t0, t_wr_us = 5000, stretch_mode = 0, rng = 1;
static uint8_t bme_ptr;
static uint32_t tmo;                // cycles without an edge before a transfer is abandoned

// timing marks (cycle counter) and the shortest intervals seen, in cycles
static uint32_t t_fall, t_rise, t_sda, t_start, t_stop;
static bool have_rise, have_stop;
struct Stats {
  uint32_t starts, rstarts, stops, acks, nacks, polls, rx, tx, writes, stretches,
           stretch_cyc, timeouts, missed;
  uint32_t tlow, thigh, tsu_dat, thd_sta, tsu_sta, tsu_sto, tbuf, period;
} st;
#define MINF(f, v) do { uint32_t v_ = (v); if (v_ < st.f) st.f = v_; } while (0)

enum { R_START = 2, R_STOP = 3, R_TIMEOUT = 4 };

static inline uint32_t pins() { return PSR; }
static inline void sda(bool let_go) { if (let_go) GDIR &= ~SDAM; else GDIR |= SDAM; }
static inline void scl(bool let_go) { if (let_go) GDIR &= ~SCLM; else GDIR |= SCLM; }
static inline void spin(uint32_t c) { uint32_t t = CYC; while (CYC - t < c) {} }
static uint32_t xs() { rng ^= rng << 13; rng ^= rng >> 17; rng ^= rng << 5; return rng; }

static void reset() {
  memset(ee, 0xFF, sizeof ee);
  memset(&st, 0, sizeof st);
  st.tlow = st.thigh = st.tsu_dat = st.thd_sta = st.tsu_sta = st.tsu_sto = st.tbuf =
      st.period = UINT32_MAX;
  ee_ptr = 0; ee_busy = false; latched = 0; bme_ptr = 0; rng = 1;
  have_rise = have_stop = false;
}

static bool ee_busy_now() {
  if (ee_busy && CYC - ee_t0 >= t_wr_us * (F_CPU_ACTUAL / 1000000)) ee_busy = false;
  return ee_busy;
}

// One bit from the master. On entry SCL is low. Returns 0/1, or R_START / R_STOP when SDA
// changes while SCL is high, or R_TIMEOUT.
static int rx_bit() {
  uint32_t p = pins(), t0 = CYC;
  bool s = p & SDAM, changed = false;
  while (!(p & SCLM)) {
    bool s2 = p & SDAM;
    if (s2 != s) { s = s2; t_sda = CYC; changed = true; }
    if (CYC - t0 > tmo) return R_TIMEOUT;
    p = pins();
  }
  uint32_t tr = CYC;
  MINF(tlow, tr - t_fall);
  if (have_rise) MINF(period, tr - t_rise);
  t_rise = tr; have_rise = true;
  if (changed) MINF(tsu_dat, tr - t_sda);
  int b = (p & SDAM) ? 1 : 0;
  for (;;) {
    p = pins();
    if (!(p & SCLM)) break;
    int b2 = (p & SDAM) ? 1 : 0;
    if (b2 != b) {
      uint32_t t = CYC;
      if (b2) { MINF(tsu_sto, t - tr); t_stop = t; have_stop = true; return R_STOP; }
      MINF(tsu_sta, t - tr); t_start = t; return R_START;
    }
    if (CYC - tr > tmo) return R_TIMEOUT;
  }
  t_fall = CYC;
  MINF(thigh, t_fall - tr);
  return b;
}

// One bit to the master: set SDA now (SCL just fell), then wait out the clock pulse.
static int tx_bit(int b) {
  sda(b);
  uint32_t t0 = CYC;
  while (!(pins() & SCLM)) if (CYC - t0 > tmo) return R_TIMEOUT;
  uint32_t tr = CYC;
  MINF(tlow, tr - t_fall);
  if (have_rise) MINF(period, tr - t_rise);
  t_rise = tr; have_rise = true;
  while (pins() & SCLM) if (CYC - tr > tmo) return R_TIMEOUT;
  t_fall = CYC;
  MINF(thigh, t_fall - tr);
  return 0;
}

static int rx_byte(uint8_t *v) {
  int x = 0;
  for (int i = 0; i < 8; i++) {
    int r = rx_bit();
    if (r > 1) return r;
    x = (x << 1) | r;
  }
  *v = x;
  return 0;
}

static int tx_byte(uint8_t v) {
  for (int i = 7; i >= 0; i--)
    if (tx_bit((v >> i) & 1)) return R_TIMEOUT;
  sda(true);                        // let go for the master's ACK
  return 0;
}

// The ninth clock of a byte the master sent: pull SDA low through it to acknowledge.
static int ack_bit(bool ack) {
  int r = tx_bit(ack ? 0 : 1);
  sda(true);
  return r;
}

// Clock stretching, right after SCL fell at a byte boundary.
static void maybe_stretch() {
  if (!stretch_mode || (xs() & 3)) return;
  uint32_t us = 1 + xs() % 40, c = us * (F_CPU_ACTUAL / 1000000);
  scl(false);
  spin(c);
  scl(true);
  st.stretches++; st.stretch_cyc += c;
}

// After SDA fell with SCL high: wait for SCL to fall (the START's hold time).
static bool start_hold() {
  uint32_t t0 = CYC;
  while (pins() & SCLM) if (CYC - t0 > tmo) return false;
  t_fall = CYC;
  MINF(thd_sta, t_fall - t_start);
  have_rise = false;                // no SCL period across a START
  return true;
}

static void ee_commit() {
  if (!latched) return;
  latched = 0;
  ee_busy = true; ee_t0 = CYC;
  st.writes++;
}

static void ee_undo() {
  for (int i = 0; i < 64; i++)
    if (latched >> i & 1) ee[ee_page + i] = backup[i];
  latched = 0;
}

// Clocks the master sends to nobody (after a NACK): skip until START or STOP.
static int skip_to_event() {
  for (;;) {
    int r = rx_bit();
    if (r > 1) return r;
  }
}

// A transfer, from the START (SDA has fallen, SCL is high) to its STOP.
static void transfer() {
  if (!start_hold()) { st.timeouts++; return; }
  for (;;) {                                        // after each START
    uint8_t a;
    int r = rx_byte(&a);
    if (r == R_START) { st.rstarts++; if (!start_hold()) { st.timeouts++; return; } continue; }
    if (r == R_STOP) { st.stops++; return; }
    if (r == R_TIMEOUT) { st.timeouts++; return; }
    uint8_t dev = a >> 1;
    bool reading = a & 1;
    bool ack = (dev == EE_ADDR && !ee_busy_now()) || dev == BME_ADDR;
    if (dev == EE_ADDR && !ack) st.polls++;
    ack ? st.acks++ : st.nacks++;
    if (ack_bit(ack)) { st.timeouts++; return; }
    if (!ack) r = skip_to_event();
    else if (!reading) {                            // the master writes
      int n = 0;
      for (;;) {
        maybe_stretch();
        uint8_t b;
        r = rx_byte(&b);
        if (r) break;
        st.rx++;
        if (dev == EE_ADDR) {
          if (n == 0) ee_ptr = (b & 0x7F) << 8;
          else if (n == 1) { ee_ptr |= b; ee_page = ee_ptr & 0x7FC0; }
          else {                                    // into the page, wrapping in the page
            int i = ee_ptr & 63;
            if (!(latched >> i & 1)) { backup[i] = ee[ee_page + i]; latched |= 1ull << i; }
            ee[ee_page + i] = b;
            ee_ptr = ee_page | ((i + 1) & 63);
          }
        } else if (n == 0) bme_ptr = b;
        n++;
        if (ack_bit(true)) { r = R_TIMEOUT; break; }
      }
      if (r == R_STOP && dev == EE_ADDR) ee_commit();
      if (r != R_STOP) ee_undo();                   // a write ends only at a STOP
    } else {                                        // the master reads
      for (;;) {
        maybe_stretch();
        uint8_t b = dev == EE_ADDR ? ee[ee_ptr] : (bme_ptr == 0xD0 ? 0x60 : bme_ptr ^ 0x5A);
        if (dev == EE_ADDR) ee_ptr = (ee_ptr + 1) & 0x7FFF; else bme_ptr++;
        if (tx_byte(b)) { r = R_TIMEOUT; break; }
        st.tx++;
        r = rx_bit();                               // the master's ACK (0) or NACK (1)
        if (r == 1) { r = skip_to_event(); break; }
        if (r) break;
      }
    }
    if (r == R_START) { st.rstarts++; if (!start_hold()) { st.timeouts++; return; } continue; }
    if (r == R_STOP) { st.stops++; return; }
    st.timeouts++;
    sda(true); scl(true);
    return;
  }
}

static void report() {
  auto ns = [](uint32_t c) -> long {
    return c == UINT32_MAX ? -1 : (long)((uint64_t)c * 1000000000ull / F_CPU_ACTUAL);
  };
  Serial.printf("{\"starts\":%lu,\"rstarts\":%lu,\"stops\":%lu,\"acks\":%lu,\"nacks\":%lu,"
                "\"polls\":%lu,\"rx\":%lu,\"tx\":%lu,\"writes\":%lu,\"stretches\":%lu,"
                "\"stretch_us\":%lu,\"timeouts\":%lu,\"missed\":%lu,",
                st.starts, st.rstarts, st.stops, st.acks, st.nacks, st.polls, st.rx, st.tx,
                st.writes, st.stretches, (unsigned long)(st.stretch_cyc / (F_CPU_ACTUAL / 1000000)),
                st.timeouts, st.missed);
  Serial.printf("\"tlow\":%ld,\"thigh\":%ld,\"tsu_dat\":%ld,\"thd_sta\":%ld,\"tsu_sta\":%ld,"
                "\"tsu_sto\":%ld,\"tbuf\":%ld,\"period\":%ld}\n",
                ns(st.tlow), ns(st.thigh), ns(st.tsu_dat), ns(st.thd_sta), ns(st.tsu_sta),
                ns(st.tsu_sto), ns(st.tbuf), ns(st.period));
}

static uint32_t crc32(const uint8_t *p, size_t n) {
  uint32_t c = 0xFFFFFFFF;
  while (n--) { c ^= *p++; for (int k = 0; k < 8; k++) c = (c >> 1) ^ (0xEDB88320 & -(c & 1)); }
  return ~c;
}

static void serve_usb() {
  static char line[32];
  static int n = 0;
  while (Serial.available()) {
    int ch = Serial.read();
    if (ch != '\n' && ch != '\r') { if (n < 31) line[n++] = ch; continue; }
    if (!n) continue;
    line[n] = 0; n = 0;
    long v = atol(line + 1);
    switch (line[0]) {
      case 'z': reset(); Serial.println("ok"); break;
      case 'w': t_wr_us = v; Serial.println("ok"); break;
      case 's': stretch_mode = v; Serial.println("ok"); break;
      case 'r': report(); break;
      case 'c': Serial.printf("crc %08lx\n", crc32(ee, constrain(v, 0, 32768))); break;
      case 'd': {
        const char *c = strchr(line, ',');
        long a = constrain(v, 0, 32767), k = c ? constrain(atol(c + 1), 0, 32768 - a) : 16;
        for (long i = 0; i < k; i++) Serial.printf("%02x", ee[a + i]);
        Serial.println();
        break;
      }
      default: Serial.println("?");
    }
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(19, INPUT_PULLUP);        // 22 kOhm pull-ups; driving = direction out, level 0
  pinMode(18, INPUT_PULLUP);
  CORE_PIN19_PORTCLEAR = SCLM;
  CORE_PIN18_PORTCLEAR = SDAM;
  tmo = F_CPU_ACTUAL / 10;          // 100 ms
  reset();
}

void loop() {
  noInterrupts();
  uint32_t t0 = CYC, window = F_CPU_ACTUAL / 500, p = pins();   // 2 ms
  if (!(p & SCLM) || !(p & SDAM)) {                 // the bus is busy and we did not see it start
    st.missed++;
    while (CYC - t0 < tmo && ((p = pins()) & (SCLM | SDAM)) != (SCLM | SDAM)) {}
    t0 = CYC; p = pins();
  }
  while (CYC - t0 < window) {
    uint32_t q = pins();
    if ((p & SCLM) && (q & SCLM) && (p & SDAM) && !(q & SDAM)) {   // SDA fell, SCL high: START
      t_start = CYC;
      if (have_stop) MINF(tbuf, t_start - t_stop);
      st.starts++;
      transfer();
      t0 = CYC; q = pins();
      if ((q & (SCLM | SDAM)) != (SCLM | SDAM)) {   // the next transfer began unseen
        st.missed++;
        while (CYC - t0 < tmo && ((q = pins()) & (SCLM | SDAM)) != (SCLM | SDAM)) {}
        t0 = CYC; q = pins();
      }
    }
    p = q;
  }
  interrupts();
  serve_usb();
}
