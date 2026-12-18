import { useEffect, useRef, useState } from 'react'
import Taro from '@tarojs/taro'
import { API_BASE_URL } from '../../core/request'
import { paintings, tracks } from './assets'

export const media = API_BASE_URL + '/evolve/media/'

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
  const [loop, setLoop] = useState(false)
  const [enabled, setEnabled] = useState(() => Taro.getStorageSync('evolve.music') !== 'off')
  const [playing, setPlaying] = useState(false)
  const audio = useRef<ReturnType<typeof Taro.createInnerAudioContext>>()
  useEffect(() => {
    if (!visible || !enabled) return
    const player = Taro.createInnerAudioContext()
    audio.current = player
    player.loop = loop
    player.volume = 0.32
    player.onPlay(() => setPlaying(true))
    player.onPause(() => setPlaying(false))
    player.onError(() => setPlaying(false))
    player.onEnded(() => setTrack(i => (i + 1) % tracks.length))
    player.src = media + tracks[track].file + '.mp3'
    player.play()
    return () => {
      audio.current = undefined
      player.destroy()
      setPlaying(false)
    }
  }, [track, enabled, visible, loop])
  function toggle(on: boolean) {
    Taro.setStorageSync('evolve.music', on ? 'on' : 'off')
    setEnabled(on)
    if (on && !playing) audio.current?.play()
  }
  function select(i: number) {
    setTrack(i)
    toggle(true)
  }
  return { track, select, playing, toggle, loop, setLoop }
}
