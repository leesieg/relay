'use strict';
// Route only the user's own wording. Only the explicit Guide
// branch can request a pointer. No model output participates in routing.
function calculatorIntent(text,previous='') {
  const raw=text.trim().replace(/^@freefall\s+/i,'').trim();
  if (/^问答|不要|不用|无需|别(?:给我|帮我|指|标|显示|切换)|只(?:说|回答|告诉)/.test(raw))
    return {kind:'qa',question:raw.replace(/^问答\s*[:：]?\s*/,'')};
  const q=raw.replace(/^(?:麻烦你?|能不能|能否|能|可以|请问|请|帮我|给我|你能|你可以|\s)+/,'')
    .replace(/(?:好吗|吗|吧|呢|嘛|呀|啊|[?？。！!，,\s])+$/,'').trim();
  if (/^(?:点击|点下|按下|替我按|输入|键入|打开|切换到|关闭|计算一下|算一下)/.test(q) &&
      !/(?:哪里|哪儿|在哪|怎么|如何|什么|多少)/.test(q)) return {kind:'unsupported'};
  const explicit=/^(?:guide\b|指引|指给我看|指一下|指出来?|指一指|指下|标出来?|标一下|标记|圈出来?|圈一下|高亮显示|高亮|显示一下|找一下|找找|找到|找出|带我找到?|我找不到|帮忙找|show me\b|highlight\b|point (?:to|at)\b)\s*[:：]?\s*/i;
  const tail=/(?:指给我看|指出来|标出来|圈出来|高亮(?:显示|一下)?|指一下|标一下|圈一下)$/;
  const repeat=/^(?:再|重新)?(?:显示一次|来一次|来一遍|显示|指|指下|指给我看|指出来?|指一次|指一遍|指一指|标出来?|圈出来?|高亮|标|指引|标一次|标一遍)(?:一下)?$/;
  const where=/(?:在(?:哪个位置|什么位置|哪|第几[行列])|的位置|怎么找|怎么按|哪个是|哪(?:个按?|一)键是|where (?:is|are))/i;
  const clean=s=>s.replace(/^(?:把|将|一下|这个|那个|计算器(?:上|里)(?:的)?|(?:我想|我要)找|告诉我|where is\s+|哪个是|哪(?:个按?|一)键是|在哪里(?:能|可以)?找到|怎么找)+/i,'')
    .replace(/(?:的位置|的?位置在哪[里儿]?|在哪[里儿边]?|在什么位置|在哪个位置|在第几[行列]|怎么找|怎么按|给我看|[？?。！!，,\s])+$/,'').trim();
  if (repeat.test(q) || /^(?:把)?(?:它|这个|那个)(?:指给我看|指出来|标出来|圈出来|标一下|指一下)$/.test(q)) {
    return previous?{kind:'guide',question:previous}:{kind:'clarify'};
  }
  if (explicit.test(q)||tail.test(q)||/^(?:帮我|请帮我|给我)找/.test(raw)) {
    let target=clean(q.replace(explicit,'').replace(tail,'').replace(/^找/,''));
    if (/^(?:它|这个|那个|该键|这个键|它的位置|一下)?$/.test(target)) target=previous;
    return target?{kind:'guide',question:target}:{kind:'clarify'};
  }
  return {kind:'qa',question:raw,hint:where.test(q)?clean(q):''};
}

function asksForCalculator(text){
  if(!text || /^@|不要|不必|无需|别(?:看|读|切换)/.test(text)) return false;
  if(/计算器.{0,12}(?:窗口|屏幕|显示|按键|上面|左边|右边|在哪)/.test(text)) return true;
  const {kind,question,hint}=calculatorIntent(text);
  const label=kind==='guide'?question:hint;
  return !!label && /^(?:计算器上?的?)?(?:数字\s*[0-9〇零一二三四五六七八九]|[0-9+÷×%=−*/-]|加号|减号|乘号|除号|百分号|等号|小数点|正负号|清除|AC)(?:按钮|按键|键)?$/i.test(label);
}

if(typeof module!=='undefined')module.exports={calculatorIntent,asksForCalculator};
