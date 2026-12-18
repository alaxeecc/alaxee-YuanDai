/* 视点运动不绑定 DOM。宿主选择何时交出相机、怎样映射输入。 */
(function (root) {
  'use strict';
  function create(T, camera) {
    const velocity = new T.Vector3(), target = new T.Vector3();
    const euler = new T.Euler(0,0,0,'YXZ');
    const right = new T.Vector3(), forward = new T.Vector3();
    let yaw=0, pitch=0;
    function stop() { velocity.set(0,0,0); }
    function take() {
      euler.setFromQuaternion(camera.quaternion,'YXZ');
      yaw=euler.y; pitch=euler.x;
      stop();
    }
    function look(horizontal,vertical) {
      yaw+=horizontal;
      pitch=T.MathUtils.clamp(pitch+vertical,-Math.PI*.4999,Math.PI*.4999);
      camera.quaternion.setFromEuler(euler.set(pitch,yaw,0,'YXZ'));
    }
    function move(dt, ahead, across, rise, speed, immediate=false) {
      forward.set(0,0,-1).applyQuaternion(camera.quaternion);
      right.set(1,0,0).applyQuaternion(camera.quaternion);
      target.copy(forward).multiplyScalar(ahead).addScaledVector(right,across);
      target.y+=rise;
      target.clampLength(0,1).multiplyScalar(speed);
      velocity.lerp(target,immediate ? 1 : 1-Math.exp(-dt*9));
      if (velocity.lengthSq()<.0001) stop();
      camera.position.addScaledVector(velocity,dt);
      return velocity.lengthSq()>0;
    }
    take();
    return {take,look,move,stop};
  }
  root.YuandaiFlight = Object.freeze({create});
})(globalThis);
