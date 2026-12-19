import { useEffect, useRef, useState } from 'react'
import Taro from '@tarojs/taro'
import { API_BASE_URL } from '../../core/request'
import { paintings, tracks } from './assets'

export const media = API_BASE_URL + '/evolve/media/'
const TRACK_SECONDS = 5 * 60
const MUSIC_VOLUME = 0.224 // 70% of the previous 0.32
type Player = ReturnType<typeof Taro.createInnerAudioContext>

export function nextPainting() {
  const saved = Taro.getStorageSync('evolve.art')
  const previous = typeof saved?.last === 'number' ? saved.last : -1
  let bag: number[] = Array.isArray(saved?.bag) ? saved.bag.filter(i => paintings[i]) : []
  if (!bag.length) bag = paintings.map((_,i) => i)
  let i = Math.floor(Math.random() * bag.length)
  if (bag[i] === previous && bag.length > 1) i = (i + 1) % bag.length
  const [last] = bag.splice(i, 1)
  Taro.setStorageSync('evolve.art', {last, bag})
  return last
}

export function useAmbience(visible: boolean) {
  const [track, setTrack] = useState(0)
  const [loop, updateLoop] = useState(false)
  const [enabled, setEnabled] = useState(() => Taro.getStorageSync('evolve.music') !== 'off')
  const [playing, setPlaying] = useState(false)
  const audio = useRef<Player>()
  const clock = useRef({ index: -1, elapsed: 0, position: 0, repeat: false })

  function play(player: Player) {
    // H5 can reject autoplay. Keep the manual play button available.
    Promise.resolve(player.play()).catch(() => {
      if (audio.current === player) setPlaying(false)
    })
  }

  useEffect(() => {
    const player = Taro.createInnerAudioContext()
    audio.current = player
    player.loop = true
    player.volume = MUSIC_VOLUME
    const timer = clock.current
    timer.index = -1
    const stopped = () => { if (audio.current === player) setPlaying(false) }
    player.onPlay(() => { if (audio.current === player) setPlaying(true) })
    player.onPause(stopped)
    player.onError(stopped)
    player.onStop(() => {
      timer.position = 0
      stopped()
    })
    player.onTimeUpdate(() => {
      if (audio.current !== player || player.paused) return
      // Count audio progress across short clip loops, excluding pauses and buffering.
      const position = player.currentTime
      const wrap = position < timer.position ? player.duration : 0
      const delta = position + wrap - timer.position
      timer.position = position
      if (timer.repeat || !Number.isFinite(delta) || delta <= 0) return
      timer.elapsed += delta
      if (timer.elapsed >= TRACK_SECONDS) setTrack((timer.index + 1) % tracks.length)
    })
    return () => {
      audio.current = undefined
      player.destroy()
      setPlaying(false)
    }
  }, [])

  useEffect(() => {
    const player = audio.current
    if (!player) return
    if (!visible || !enabled) {
      if (!player.paused) player.pause()
      return
    }
    const timer = clock.current
    if (timer.index !== track) {
      timer.index = track
      timer.elapsed = timer.position = 0
      player.src = media + tracks[track].file + '.mp3'
    }
    play(player)
  }, [track, enabled, visible])

  function setLoop(repeat: boolean) {
    clock.current.repeat = repeat
    clock.current.elapsed = 0
    updateLoop(repeat)
  }
  function toggle(on: boolean) {
    Taro.setStorageSync('evolve.music', on ? 'on' : 'off')
    setEnabled(on)
    if (on && enabled && visible && !playing && audio.current) play(audio.current)
  }
  function select(i: number) {
    if (i === track) return toggle(true)
    setTrack(i)
    Taro.setStorageSync('evolve.music', 'on')
    setEnabled(true)
  }
  return { track, select, playing, toggle, loop, setLoop }
}
