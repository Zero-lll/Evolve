export const paintings = [
  { file: 'iris', title: '鸢尾花', author: '梵高', year: 1889, focus: '35% 16%' },
  { file: 'lilies', title: '睡莲', author: '莫奈', year: 1906, focus: '59% 45%' },
  { file: 'wheat', title: '麦田与柏树', author: '梵高', year: 1889, focus: '90% 47%' },
  { file: 'garden', title: '吉维尼花园', author: '莫奈', year: '约1900', focus: '53% 48%' },
  { file: 'rhone', title: '罗讷河上的星夜', author: '梵高', year: 1888, focus: '56% 54%' },
  { file: 'birch', title: '白桦林', author: '克里姆特', year: 1903, focus: '48% 52%' },
  { file: 'sunset', title: '埃特勒塔日落', author: '莫奈', year: 1883, focus: '68% 50%' },
  { file: 'almond', title: '盛开的杏树', author: '梵高', year: 1888, focus: '55% 50%' },
  { file: 'coast', title: '暮色风景', author: '克罗斯', focus: '48% 48%' },
]
export const tracks = [
  { file: 'afterglow', title: '晚霞', sound: '轻柔琴声' },
  { file: 'tide', title: '听海', sound: '拨弦与潮声' },
  { file: 'spring', title: '清泉流水', sound: '浅溪流过石间' },
  { file: 'meadow', title: '风吹麦浪', sound: '微风拂过，叶片沙沙' },
  { file: 'summer-night', title: '夏夜', sound: '夜色里的虫鸣' },
]

const paths = {
  "coach": "M20.6 16a9.8 9.8 0 1 0-16.9 1.5L3 22l4.8-1.6a10 10 0 0 0 12.8-4.4ZM8 11v1m4-4v7m4-5v3",
  "growth": "M12 21v-6C12 8 16 4 22 4c0 6-3 11-10 11ZM12 18C6 18 2 15 2 9c6 0 10 3 10 9Z",
  "memory": "M6 3h13a1 1 0 0 1 1 1v16H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2ZM4 18q0-2 2-2h14M9 3v8l2.5-2 2.5 2V3",
  "mic": "M9 6a3 3 0 0 1 6 0v6a3 3 0 0 1-6 0zM5 11a7 7 0 0 0 14 0m-7 7v4",
  "art": "M6 3H18Q21 3 21 6V18Q21 21 18 21H6Q3 21 3 18V6Q3 3 6 3ZM3 17l5-5 4 4 5-6 4 5M10 8a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0Z",
  "edit": "M4 19l1-5L17 2l5 5L10 19l-6 1zm11-15 5 5M5 14l5 5M3 23h18",
  "right": "M9 5l7 7-7 7",
  "wave": "M3 9v6m4-10v14m5-11v8m5-10v12m4-7v2"
}
export function icon(name: keyof typeof paths) {
  return 'data:image/svg+xml,' + encodeURIComponent(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="white" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="' + paths[name] + '"/></svg>'
  )
}
