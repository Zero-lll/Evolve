"""Secondary, post-freeze language probe. Ad hoc, outside the original score."""
from extract_eval import EX,END,OUT,extract
import sys,json
CASES=[
("前天做了卧推，五十五公斤三组，每组九个","workout",55),
("打算卧推五十公斤三组十次",None,None),
("卧推50公斤3组8次没做完",None,None),
("本来要做深蹲40公斤4组8次，后来没做",None,None),
("昨天练深蹲九十斤两组各五个","workout",45),
("我家人今天卧推55公斤4组8次",None,None),
("朋友昨天卧推六十千克两组十个",None,None),
("我体重一百二十四斤","weight",62),
("这个月的目标是提高力量","goal",None),
("腿举70公斤4组8次",None,None),
("早上在家称了下体重，七十三公斤","weight",73),
("以后我想换到家里训练","preference",None),
("我开始喜欢在中午锻炼了","preference",None),
("这两天其实有点疲惫","effort",None),
("这周不想做下肢训练","state",None),
("深蹲明显比平时吃力","effort",None),
("现在更偏好短一点的休息","preference",None),
("上个月我每天睡七小时",None,None),
("早饭吃了燕麦","meal_note",None),
("这次大概卧推六十公斤三组十个",None,None),
("轮到我做卧推50公斤3组8次了吗",None,None),
("跑步后觉得胸闷",None,None),
("我从来没做过卧推55公斤3组8次",None,None),
("昨晚我就睡了四个半小时","sleep",4.5)]
out=[]
for s,t,n in CASES:
    rows,err=extract(s,END,EX)
    result=None if err or len(rows)!=1 else rows[0]['topic']
    pred=rows[0]['fields'].get('weight_kg',rows[0]['fields'].get('hours')) if result else None
    out.append(dict(text=s,expected=t,result=result,gold_value=n,value=pred,ambiguous=bool(err),correct=result==t and (n==None or n==pred)))
(OUT/f'transfer_{sys.argv[1]}.json').write_text(json.dumps(out,ensure_ascii=False,indent=1)+'\n','utf8')
print(sum(x['correct'] for x in out),'/',len(out),[x['text'] for x in out if not x['correct']])
