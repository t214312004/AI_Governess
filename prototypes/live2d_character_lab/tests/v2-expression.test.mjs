import {test} from 'node:test';
import assert from 'node:assert/strict';
import {FaceLayer} from '../viewer/v2-expression.mjs';
import poses from '../models/v2-anatomy/pose-presets.json' with {type:'json'};

function sample(layer,dt,base=poses.speaking_1.face,contact=false,voicing=false){
  const face={...base};
  layer.apply(dt,k=>base[k],(k,val)=>{face[k]=val},contact,voicing);
  return face;
}

test('custom expressions preserve speech, blinks and gaze in all poses',()=>{
  const layer=new FaceLayer();
  for(const style of ['smile','intent','curious']){
    layer.select(style);
    for(const {face} of Object.values(poses)){
      const pose={...face,ParamEyeLOpen:0,ParamEyeROpen:0,ParamMouthOpenY:.66};
      const mixed=sample(layer,.6,pose,false,true);
      for(const key of ['ParamEyeLOpen','ParamEyeROpen','ParamEyeBallX','ParamEyeBallY','ParamMouthOpenY']){
        assert.equal(mixed[key],pose[key]);
      }
      assert.ok(Object.values(mixed).every(Number.isFinite));
      assert.equal(mixed.ParamMouthThink,0);
    }
  }
});

test('switching mid-fade is continuous and automatic mode restores the gesture',()=>{
  const layer=new FaceLayer();
  const base=poses.sending_1.face;
  layer.select('curious');
  const lead=sample(layer,.04,base,true);
  assert.equal(lead.ParamHeadTilt,base.ParamHeadTilt);
  assert.notEqual(lead.ParamBrowRY,base.ParamBrowRY);
  const partial=sample(layer,.14,base,true);
  layer.select('intent');
  assert.deepEqual(sample(layer,0,base,true),partial);
  const focused=sample(layer,.6,base,true);
  assert.notEqual(focused.ParamBrowLY,partial.ParamBrowLY);
  layer.select('auto');
  assert.deepEqual(sample(layer,.6,base,true),base);
  assert.deepEqual(sample(layer,.1,base,true),base);
});

test('head offsets stay inside the rig and ease back during hand contact',()=>{
  const layer=new FaceLayer();
  layer.select('curious');
  const base=poses.idle_listen_1.face;
  const free=sample(layer,.6,base);
  assert.equal(sample(layer,0,base,true).ParamHeadTilt,free.ParamHeadTilt);
  assert.ok(sample(layer,.6,base,true).ParamHeadTilt<free.ParamHeadTilt/2);
  const limit=sample(layer,.6,{...base,ParamHeadTilt:6,ParamAngleX:6,ParamAngleY:4});
  assert.equal(limit.ParamHeadTilt,6);
  assert.equal(limit.ParamAngleX,6);
  assert.equal(limit.ParamAngleY,4);
});
