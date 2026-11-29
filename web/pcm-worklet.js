/* AudioWorklet for hands-free mode: mic audio → 16 kHz mono 16-bit PCM in 100 ms frames, plus a level. */
class Pcm16k extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ratio = sampleRate / 16000;
    this.frame = new Int16Array(1600); // 100 ms at 16 kHz
    this.filled = 0;
    this.carry = 0; // fractional input position between calls
    this.acc = 0;
    this.count = 0;
    this.energy = 0;
  }

  process(inputs) {
    const input = inputs[0] && inputs[0][0];
    if (!input) return true;
    // Average each run of input samples into one output sample (a simple low-pass before decimating).
    for (let i = 0; i < input.length; i += 1) {
      this.acc += input[i];
      this.count += 1;
      this.carry += 1;
      if (this.carry >= this.ratio) {
        this.carry -= this.ratio;
        const v = Math.max(-1, Math.min(1, this.acc / this.count));
        this.acc = 0;
        this.count = 0;
        this.energy += v * v;
        this.frame[this.filled] = v < 0 ? v * 0x8000 : v * 0x7fff;
        this.filled += 1;
        if (this.filled === this.frame.length) {
          const level = Math.sqrt(this.energy / this.frame.length);
          this.port.postMessage({ pcm: this.frame.buffer, level }, [this.frame.buffer]);
          this.frame = new Int16Array(1600);
          this.filled = 0;
          this.energy = 0;
        }
      }
    }
    return true;
  }
}

registerProcessor("pcm-16k", Pcm16k);
