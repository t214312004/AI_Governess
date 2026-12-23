import {writeFile} from 'node:fs/promises';
import assert from 'node:assert/strict';

export async function summarizeSleeves({moc3,frames,poses},suffix) {
  const round=n=>+n.toFixed(2);
  const changes=[];
  for (const [path,rows] of Object.entries(frames)) {
    for (let frame=1;frame<rows.length;frame++) {
      for(const [index,side] of ['Left','Right'].entries()) {
        const a=rows[frame-1][index],b=rows[frame][index];
        const delta=i=>round(Math.abs(b[i]-a[i]));
        changes.push({path,frame,side,swap:(a[6]>=.5)!==(b[6]>=.5),length:delta(3),bare:delta(4),
          coverage:delta(5),roll:delta(6),light:b[10],rim:Math.max(delta(7),delta(8),delta(9))});
      }
    }
  }
  const stats={};
  for (const group of ['Left','Right','Switch','All']) {
    const rows=changes.filter(c=>group==='All'||(group==='Switch'?c.swap:c.side===group));
    const stat=stats[group]={count:rows.length};
    assert.ok(rows.length,group);
    for(const key of ['length','bare','coverage','rim','light','roll']){
      const sorted=rows.slice().sort((a,b)=>a[key]-b[key]);
      stat[key]={mean:round(rows.reduce((s,c)=>s+c[key],0)/rows.length),
        p95:sorted[Math.ceil(rows.length*.95)-1][key],max:sorted.at(-1)[key],worst:sorted.at(-1)};
    }
    console.log(group,rows.length,'max length / bare / coverage / rim',
      stat.length.max,stat.bare.max,stat.coverage.max,stat.rim.max);
  }
  const rest=Object.fromEntries(Object.entries(poses).filter(([key])=>key.startsWith('Gesture_')).map(([key,rows])=>[key,rows[0]]));
  const report={moc3,units:'Source px. Coverage delta in percentage points. Frame is zero-based within path. Rim is maximum exposed-length change at x = -32, 0, 32. Switch is the 50% crossing. Light is the mean absolute change in right elbow cloth luma on a 0-255 scale.',rest,stats,switches:changes.filter(c=>c.swap)};
  await writeFile('reports/v2-r25/sleeve-'+suffix+'.json',JSON.stringify(report,null,2)+'\n');
  assert.equal(stats.Switch.count,20);
  if(suffix.endsWith('check')){
    // Reject a sudden flash anywhere along either direction of a roll.
    assert.ok(stats.Right.light.max<5,JSON.stringify(stats.Right.light.worst));
    assert.ok(stats.Right.roll.max<.18,JSON.stringify(stats.Right.roll.worst));
    // Compare the midpoint of the roll with the old view switch.
    assert.ok(stats.Switch.length.max<9,JSON.stringify(stats.Switch.length.worst));
    assert.ok(stats.Switch.coverage.max<1,JSON.stringify(stats.Switch.coverage.worst));
    assert.ok(stats.All.coverage.max<3,JSON.stringify(stats.All.coverage.worst));
    assert.ok(stats.Switch.rim.max<=16,JSON.stringify(stats.Switch.rim.worst));
  }
}
