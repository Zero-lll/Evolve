import Taro from '@tarojs/taro'

export type Recording = { finish: () => void; cancel: () => void }
type Receiver = {
  ready: () => void
  done: (wav: ArrayBuffer) => void
  failed: () => void
}

// WeChat's recorder is shared and its event listeners survive page changes.
let manager: ReturnType<typeof Taro.getRecorderManager> | undefined
let active: Receiver | undefined
let closing = false

function nativeRecording(receiver: Receiver): Recording {
  if (active || closing) throw new Error('录音尚未结束')
  if (!manager) {
    manager = Taro.getRecorderManager()
    manager.onStart(() => {
      if (closing) manager?.stop()
      else active?.ready()
    })
    manager.onInterruptionBegin?.(()=>{ if(active)manager?.stop() })
    manager.onError(() => {
      const target = active
      closing = false
      active = undefined
      target?.failed()
    })
    manager.onStop(({ tempFilePath }) => {
      const target = active
      closing = false
      active = undefined
      const fs = Taro.getFileSystemManager()
      const clear = () => fs.unlink({filePath: tempFilePath, fail: () => {}})
      if (!target) return clear()
      fs.readFile({
        filePath: tempFilePath,
        success: ({data}) => typeof data === 'string' ? target.failed() : target.done(data),
        fail: target.failed,
        complete: clear
      })
    })
  }
  active = receiver
  try {
    manager.start({format: 'wav', duration: 30000, sampleRate: 16000, numberOfChannels: 1, encodeBitRate: 48000})
  } catch (error) {
    active = undefined
    throw error
  }
  return {
    finish: () => { if (active === receiver) manager?.stop() },
    cancel: () => {
      if (active !== receiver) return
      active = undefined
      closing = true
      manager?.stop()
    }
  }
}

function encodeWav(frames: Float32Array[], rate: number) {
  const samples = new Float32Array(frames.reduce((total, block) => total + block.length, 0))
  let offset = 0
  for (const block of frames) { samples.set(block, offset); offset += block.length }
  const length = Math.min(480000, Math.floor(samples.length * 16000 / rate))
  const data = new ArrayBuffer(44 + 2 * length)
  const view = new DataView(data)
  const put = (start: number, text: string) => {
    for (let i = 0; i < text.length; i++) view.setUint8(start + i, text.charCodeAt(i))
  }
  put(0, 'RIFF')
  view.setUint32(4, 36 + length * 2, true)
  put(8, 'WAVEfmt ')
  view.setUint32(16, 16, true)
  view.setUint16(20, 1, true)
  view.setUint16(22, 1, true)
  view.setUint32(24, 16000, true)
  view.setUint32(28, 32000, true)
  view.setUint16(32, 2, true)
  view.setUint16(34, 16, true)
  put(36, 'data')
  view.setUint32(40, length * 2, true)
  for (let i = 0; i < length; i++) {
    const sample = samples[Math.floor(i * rate / 16000)]
    view.setInt16(44 + 2 * i, Math.max(-32768, Math.min(32767, sample * 32768)), true)
  }
  return data
}

function browserRecording(receiver: Receiver): Recording {
  const ctx = new AudioContext({sampleRate: 16000})
  const frames: Float32Array[] = []
  let stream: MediaStream | undefined
  let timer: ReturnType<typeof setTimeout>
  let closed = false
  function cancel() {
    if (closed) return
    closed = true
    clearTimeout(timer)
    stream?.getTracks().forEach(track => track.stop())
    void ctx.close()
  }
  function finish() {
    if (closed) return
    cancel()
    if(frames.length) receiver.done(encodeWav(frames, ctx.sampleRate))
    else receiver.failed()
  }
  async function start() {
    await ctx.resume()
    if (closed) return
    stream = await navigator.mediaDevices.getUserMedia({audio:true})
    if (closed) {
      stream.getTracks().forEach(track => track.stop())
      return
    }
    stream.getAudioTracks().forEach(track=>{track.onended=finish;track.onmute=finish})
    const capture = ctx.createScriptProcessor(2048, 1, 1)
    ctx.createMediaStreamSource(stream).connect(capture)
    capture.onaudioprocess = e => {
      if (!closed) frames.push(e.inputBuffer.getChannelData(0).slice())
    }
    capture.connect(ctx.destination)
    timer = setTimeout(finish, 30000)
    receiver.ready()
  }
  void start().catch(() => { if (!closed) { cancel(); receiver.failed() } })
  return { finish, cancel }
}

export function record(receiver: Receiver) {
  return process.env.TARO_ENV === 'h5' ? browserRecording(receiver) : nativeRecording(receiver)
}
