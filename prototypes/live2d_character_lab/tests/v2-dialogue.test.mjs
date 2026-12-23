import test from 'node:test';
import assert from 'node:assert/strict';
import {DialogueSession, dialogueFrame, expressionCue, speechStart} from '../viewer/v2-dialogue.mjs';

test('speech clock leads with the pointing hand, then stops exactly on the clip boundary',()=>{
  const at=t=>dialogueFrame(speechStart+t,9);
  assert.equal(at(-.5).pose,'speaking_1');
  assert.equal(at(-.5).speech,null);
  assert.equal(at(0).speech,0);
  assert.equal(at(3).pose,'speaking_3');
  assert.equal(at(6).pose,'speaking_7');
  assert.equal(at(9).state,'HOT_LISTEN');
  assert.equal(at(9).speech,null);
  assert.ok(at(15.5).done);
});

test('an interruption discards the remaining voice and the old reply-wait cue',()=>{
  for(const cut of [speechStart,speechStart+3,speechStart+8.99]){
    for(let i=0;i<500;i++){
      const f=dialogueFrame(cut+i/60,9,cut);
      assert.equal(f.speech,null);
      assert.equal(f.state,i<270?'COLLECTING':'IDLE_LISTEN');
      assert.equal(f.done,i>=390);
    }
  }
});

test('reference expressions fade out before the next pose',()=>{
  for(const [pose,t,ref] of [['collecting_1',1.6,'collecting_4'],['sending_1',1,'sending_5'],
    ['hot_listen_1',1,'hot_listen_2'],['hot_listen_1',2.5,'hot_listen_3']]){
    assert.deepEqual(expressionCue(pose,t),[ref,1]);
    assert.equal(expressionCue(pose,0)[1],0);
    assert.equal(expressionCue(pose,3.4)[1],0);
  }
  assert.equal(expressionCue('speaking_1',1)[1],0);
});

test('a quick answer can supersede a chin gesture still in flight',()=>{
  const session=new DialogueSession(9,'fast');
  assert.equal(session.at(.6).phase,1);
  assert.equal(session.at(1.7).phase,2);
  assert.equal(session.at(1.9).pose,'speaking_1');
  assert.equal(session.at(2.54).speech,null);
  assert.equal(session.at(2.55).speech,0);
  assert.equal(session.at(11.6).state,'HOT_LISTEN');
  assert.equal(session.at(14.4).done,true);
});

test('the long wait stays silent for 45 seconds and can be shortened or cancelled',()=>{
  const session=new DialogueSession(9,'long');
  for(let j=0;j<45*60;j++){
    const f=session.at(6.25+j/60);
    assert.equal(f.state,'SENDING');
    assert.equal(f.speech,null);
  }
  assert.equal(session.at(52).speech,0);
  assert.ok(session.reply(30));
  assert.equal(session.reply(30),false);
  assert.equal(session.reply(30.1),false);
  assert.equal(session.turn,2);
  assert.equal(session.at(30.9).speech,0);
  assert.equal(session.at(52).done,true);
  const cancelled=new DialogueSession(9,'long');
  assert.ok(cancelled.interrupt(51.9));
  assert.equal(cancelled.at(52).speech,null);
  assert.equal(cancelled.at(61).done,true);
});

test('a new turn cannot inherit audio from an interrupted turn',()=>{
  const session=new DialogueSession(9);
  assert.equal(session.interrupt(.2),false);
  assert.equal(session.reply(.2),false);
  for(const t of [11,13,14.5,16.5]){
    assert.equal(session.at(t).state,'SPEAKING');
    assert.equal(session.reply(t),false);
    assert.ok(session.interrupt(t));
    assert.equal(session.interrupt(t),false);
    assert.equal(session.at(t+.3).speech,null);
    assert.ok(session.reply(t+.4));
    assert.equal(session.at(t+.41).state,'SENDING');
    assert.equal(session.at(t+1.2).speech,null);
  }
  assert.equal(session.turn,5);
  assert.equal(session.at(19.75).state,'SPEAKING');
  assert.equal(session.at(27).state,'HOT_LISTEN');
  assert.ok(session.interrupt(27));
  assert.equal(session.at(27).state,'COLLECTING');
  assert.equal(session.at(34).done,true);
});
