// wordcount.mjs —— 讲稿字数单一真源。汉字数才是「讲多久」的可靠口径，
// 「非空白字符数」会把公式符号、标点也算进去，导致同一份讲稿报出好几个数（已踩过）。
export function countHan(text) {
  return (text.match(/[\u4e00-\u9fa5]/g) || []).length;
}
// 口播语速：中文汇报 220 汉字/分钟（偏慢的学术语速；快讲可到 260）
export const HAN_PER_MIN = 220;
export function minutesOf(han) {
  return Math.round(han / HAN_PER_MIN);
}
