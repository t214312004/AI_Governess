// Distinguish a change in apparent palm size from the reach of the fingers.
// Compare both sides separately at every drawing change in the 42 paths.
import { writeFile } from 'node:fs/promises';
import assert from 'node:assert/strict';

export async function summarizePalms(samples,moc3,suffix) {
  const changes=[],adjacent=[];
  for(const [path,frames] of Object.entries(samples)) {
    if(!path.includes('__'))continue;
    for(const [index,side] of ['Left','Right'].entries()){
      for(let i=1;i<frames.length;i++){
        const a=frames[i-1][index],b=frames[i][index];
        const delta=k=>+Math.abs(b[k]-a[k]).toFixed(2);
        const change={path,side,frame:i,from:a[0],to:b[0],
          width:delta(1),reach:delta(2),area:delta(3),offset:delta(4),
          areaPercent:+(100*delta(3)/Math.max(a[3],b[3])).toFixed(2)};
        adjacent.push(change);
        if(a[0]!==b[0])changes.push(change);
      }
    }
  }
  assert.equal(new Set(changes.map(x=>x.path)).size,42);
  const summary={};
  for(const side of ['Left','Right','Both','AllFrames']){
    const cuts=side==='AllFrames' ? adjacent : changes.filter(x=>side==='Both'||side===x.side);
    const totals=summary[side]={changes:cuts.length};
    for(const metric of ['width','reach','area','offset','areaPercent']){
      const sorted=cuts.slice().sort((a,b)=>a[metric]-b[metric]);
      totals[metric]={
        mean:+(sorted.reduce((n,x)=>n+x[metric],0)/cuts.length).toFixed(2),
        p95:sorted[Math.ceil(cuts.length*.95)-1][metric],
        max:sorted.at(-1)[metric],worst:sorted.at(-1)
      };
    }
    console.log(side,cuts.length,...['width','reach','area','offset'].map(k=>k+' '+totals[k].mean+'/'+totals[k].max));
  }
  const report={moc3,columns:'Left then Right [hand, mean palm arc width (radius 45..115 px), reach p99.8 px, projected hand area px^2, lateral centroid in forearm frame px, curl]',summary,changes,samples};
  await writeFile('reports/v2-r25/palm-'+suffix+'.json',JSON.stringify(report)+'\n');
  if(suffix.endsWith('check')){
    assert.equal(summary.Left.changes,36);
    // Four paths between the two chin poses and the chest now pass
    // through the half-open hand before the palm touches the chest.
    assert.equal(summary.Right.changes,58);
    // Guard the 42 authored paths against returning to the r12 size jumps.
    const {width,area,reach}=summary.Both;
    assert.ok(width.mean<16 && width.max<45,JSON.stringify(width));
    assert.ok(area.mean<1800 && reach.mean<20,JSON.stringify({area,reach}));
    // Exercise each direction separately. Averaging both hands would
    // hide a single bad cut, or a sudden collapse within the same view.
    for(const [from,to] of [['Hand01','Hand13'],['Hand13','Hand01']]){
      const cut=changes.find(c=>c.from===from && c.to===to);
      assert.ok(cut && cut.areaPercent<4 && cut.reach<=32,JSON.stringify(cut));
    }
    assert.ok(summary.Both.offset.max<12,JSON.stringify(summary.Both.offset.worst));
    assert.ok(summary.AllFrames.areaPercent.max<20,JSON.stringify(summary.AllFrames.areaPercent.worst));
  }
}
