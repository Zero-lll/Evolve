import { View, Text } from '@tarojs/components'
import Taro, { useLoad } from '@tarojs/taro'

import { isAuthenticated, saveTokens, clearTokens } from '../../core/storage'
import { routeForProfile } from '../../services/auth'
import { profileApi } from '../../services/profile'
import './index.scss'

export default function Index () {
  useLoad(() => {
    const redirect = async () => {
      if (process.env.TARO_ENV === 'h5' && ['http://127.0.0.1:18128','http://127.0.0.1:18130'].includes(window.location.origin)) {
        const raw = sessionStorage.getItem('evolve-showcase')
        if (raw) {
          sessionStorage.removeItem('evolve-showcase')
          const login = JSON.parse(raw)
          clearTokens()
          saveTokens(login.access, login.refresh)
        }
      }
      if (!isAuthenticated()) {
        await Taro.reLaunch({ url: '/pages/login/index' })
        return
      }
      try {
        const profile = await profileApi.get()
        await Taro.reLaunch({ url: routeForProfile(profile.onboarding_completed) })
      } catch (_) {
        await Taro.reLaunch({ url: '/pages/login/index' })
      }
    }
    setTimeout(() => void redirect(), 80)
  })

  return (
    <View className='index'>
      <Text className='brand-name'>Evolve<Text className='brand-dot'>.</Text></Text>
      <Text className='brand-subtitle'>练完了，随口记一笔。</Text>
    </View>
  )
}
