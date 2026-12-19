import Taro from '@tarojs/taro'

export const day = ['', '周一', '周二', '周三', '周四', '周五', '周六', '周日']
export const tab = (name: string) => Taro.switchTab({url: '/pages/' + name + '/index'})
export const openPage = (name: string) => Taro.navigateTo({url: '/pages/' + name + '/index' + (name==='plan-builder'||name==='workout-active'?'?from=evolve':'')})
export const reviewProposal = (id: string) => Taro.navigateTo({url:'/pages/plan-proposal-detail/index?id=' + encodeURIComponent(id)})
