// 演示时钟和对话只存在于这个外壳。每条证据单独标明说话者，不从 kind 猜原话。
(() => {
  const memories = [], speakers = {}, tasks = [];
  const time = day => Date.parse(`2026-${day}T12:00:00+08:00`) / 1000;
  function add(id, day, kind, content, evidence = '', speaker = '你', replaces = '') {
    const item = {id, kind, content, evidence, created_at: time(day), source: speaker === '推测' || speaker === '远黛' ? 'agent_inferred' : 'user_stated',
      status: 'active', info: {state:'active'}, replaces};
    if (replaces) {
      const old = memories.find(m => m.id === replaces);
      old.status = 'negated'; old.info = {state:'corrected', into:id};
    }
    if (speaker === '你' || speaker === '远黛') speakers[id] = speaker;
    memories.push(item);
    return item;
  }
  add('door1','02-18','preference','你到家时，想听我说「欢迎回家」。','以后我说我回来了，你就说一句「欢迎回家」好不好？');
  add('door','09-07','preference','你说「我回来了」时，回一句「回来啦」，不用说「欢迎回家」。','还是说「回来啦」吧。像家里本来就有人。','你','door1').core = true;
  add('cat','10-26','event','下班时你常绕去修车铺，看一只叫橘子的猫。','又绕了两条街去看橘子。修车铺一关门，它就往人家坐垫上睡。');
  add('name','10-27','episode','我们给修车铺的小猫起过三个名字，最后还是叫橘子。','轮胎、阿扳、橘子，你选一个。');
  add('sound','10-31','lesson','你分享街上录到的声音，先听完，不抢着辨认。','等一下，后面才是我要给你听的。');
  add('piano0','03-16','plan','今年想把外婆爱听的那首曲子弹完。','我准备把那首曲子捡起来，年底前应该能弹完吧。');
  add('piano','08-05','plan','练琴不定截止日期，弹会一小段就录给外婆。','不等整首了。她现在就想听，错两个音也想听。','你','piano0');
  add('piano2','08-09','episode','外婆听了第一段，发回一段跟着哼的语音。','给你听两段，第一段是我，第二段是外婆。');
  add('tape','08-10','self','我答应过你，那两段录音要按原来的顺序听。','先听琴，再听哼唱。这个顺序我记下了。','远黛');
  add('train','04-09','preference','坐火车你喜欢靠窗，尤其是快进站的那一段。','快到站的时候，可以从窗户看见好多人的阳台。');
  add('seats','05-01','fact','你留着一张褪了色的蓝车票，夹在字典的「归」字那页。','字典翻到归，车票还在。');
  add('ink','06-01','event','你用完了第一瓶蓝黑墨水，瓶子洗干净拿来养薄荷。','看，刚好插得下一枝。');
  add('basil','06-07','episode','我们第一次把薄荷的新根看成了瓶子上的划痕。','你看那个白线，是不是裂了？');
  add('green','06-19','knowledge','薄荷的茎节可以长出不定根。','','资料');
  add('chair','11-13','preference','你读书时喜欢有点声音，最好是隔壁有人在洗碗。','太安静了反而看不进去，隔壁一洗碗就好了。');
  add('listen','11-18','lesson','你说「听我说完」时，先不提建议。','不用想怎么解决，先让我把今天讲完。').core = true;
  add('book','02-23','fact','借来的书里，你只夹纸条，不折角。','折角的都是我自己的书。');
  add('bridge','09-25','episode','我们数过旧桥上的路灯，有一盏总是迟几秒亮。','今天走慢了一点，终于等到最后一盏了。');
  add('walk','09-28','self','我想给走过的路取名，那一段就叫「再等一盏」。','那条路叫「再等一盏」怎么样？','远黛');
  add('word','11-03','preference','你把下过雨的柏油路叫作黑糖。','你看这条路，亮得像刚刚熬好的黑糖。');
  add('rain','07-06','knowledge','雨后泥土的气味，有一部分来自土臭素。','','资料');
  add('noodle','01-18','preference','番茄面要多放一点糖，鸡蛋最后才下。','家里一直是甜的，我第一次在外面吃还以为店里忘了放。');
  add('half','01-29','episode','我们把两人份的面谱改成了一人份，只有鸡蛋没减半。','半个蛋怎么办？算了，给我加餐。');
  add('post','03-04','plan','搬完家的第一件事是给旧地址寄一张明信片。','想告诉下一位住客，窗外那棵树四月才开花。');
  add('tree','04-12','event','旧窗外的那棵树，今年四月十二日开了第一朵花。','楼下阿姨发照片来了，真的开了。');
  add('film','05-17','preference','看完电影你会等到片尾字幕全部走完。','有时候最后一个名字后面还有一声笑。');
  add('cloud','06-26','other','你也许喜欢拍没有人的车站。','这几张刚好都没有人。','推测');
  add('north','07-23','plan','想在第一场雪之前，去北边看看海。','不是为了游泳，我想听冬天的浪。');
  add('leave','07-25','lesson','帮你排旅行日程时，留一个没有安排的下午。','要是每一天都填满，我怎么知道自己想去哪？');
  add('blue','08-20','self','我给窗外天色最深的那几分钟起名叫「蓝墨水」。','这一小会儿就叫蓝墨水吧。','远黛');
  add('jar','09-08','fact','你家厨房的糖罐上，有一道月牙形的缺口。','月牙朝外就知道是糖，闭着眼都不会拿错。');
  add('note','11-23','event','你把今年第一次收到的手写信，读给我听了两遍。','第二遍慢一点，你帮我听听中间那个逗号。');
  add('pause','11-24','lesson','读你的信时，空着的那一行也要停一停。','不要把两段连起来，那一行是我想了很久的地方。');
  add('last','12-09','episode','我们试了好几种落款，最后只留了一个「念」字。','写想你太重，写祝好又太轻。');
  function turn(day, question, reply, ...ids) {
    tasks.push({day:time(day), question, reply, events:[{type:'task.started',data:{memories:ids}}]});
  }
  turn('12-15','我回来了。','回来啦。今天见到橘子了吗？','door','cat');
  turn('12-12','又弹错了两个音。','要不要把这一段也发给外婆听？','piano','piano2');
  turn('12-10','这封信，你再念一次吧。','好。空着的那一行，我会停一会儿。','pause','last');
  turn('12-08','还是走老路？','走「再等一盏」吧。','bridge','walk');
  turn('11-05','一个人吃，鸡蛋放几个？','照旧，完整的一个。','half','noodle');
  window.imprintSample = {memories, speakers, tasks};
})();
