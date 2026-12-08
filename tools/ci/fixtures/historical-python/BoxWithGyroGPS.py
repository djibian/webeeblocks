from numbers import Number

lm = None
rm = None
gpsTargetList = None
gpsIdxLst = None
counter = None
saveAngle = None


from controller import Robot
from controller import GPS
from controller import LightSensor
from controller import Motor
from controller import PositionSensor
from controller import Gyro
import math

kernel_size = 10
internal_angle = 0.0

def getLSColor(camImg):
 global kernel_size
 rgb = [0] * 3
 for x in range(0,kernel_size):
  for y in range(0,kernel_size):
   for i in range(0,3):
    rgb[i] += camImg[x][y][i]
 for i in range(0,3):
  rgb[i] = int(rgb[i]/(kernel_size*kernel_size))
 return rgb
def getLSGray(camImg):
 global kernel_size
 gray = 0
 for x in range(0,kernel_size):
  for y in range(0,kernel_size):
   for i in range(0,3):
    gray += camImg[x][y][i]
 gray = int(gray/(3*kernel_size*kernel_size))
 return gray

#updates angle variable according to angular velocity from gyro
#angleCurrent = anglePast + integral of angular velocity over one timeStep since last updated angle
#should be called every time main loop repeats
def updateGyro():
 global internal_angle
 internal_angle += (timeStep / 1000.0) * (gyro.getValues())[1]

#returns current angle of robot relative to starting angle
#angle does not drop to 0 after exceeding 360
#angle % 360 will yield relative angle with maximum 360
def getAngle():
 global internal_angle
 return internal_angle * 180.0 / 3.1415

def getEncoders(posSensor):
  global encCount
  encCount[posSensor] = posSensor.getValue() / 3.1415 * 180.0
  if encCount[posSensor] != encCount[posSensor]:
    encCount[posSensor] = 0
  return False

def getObjAng(coord):
    ang = math.degrees(math.atan(coord[0]/math.fabs(coord[2])))
    return ang

myRobot = Robot()
timeStep = 32
encObj = {}
lastTimeReset = 0
gyroEnable = False
encCount = {}
lastEncReset = {}
myRobot.step(timeStep)

lm = myRobot.getDevice("left wheel")
encObj[lm] = lm.getPositionSensor()
lm.setPosition(float("inf"))
lm.setVelocity(0)
encObj[lm].enable(timeStep)
encCount[lm] = 0
lastEncReset[encObj[lm]] = 0

rm = myRobot.getDevice("right wheel")
encObj[rm] = rm.getPositionSensor()
rm.setPosition(float("inf"))
rm.setVelocity(0)
encObj[rm].enable(timeStep)
encCount[rm] = 0
lastEncReset[encObj[rm]] = 0

gyroEnable = True
gyro = myRobot.getDevice('gyro')
gyro.enable(timeStep)
gps = myRobot.getDevice('gps')
gps.enable(timeStep)
gpsTargetList = [-1.3, 1.3, 1.3, -1.3]
gpsIdxLst = [2, 0, 2, 0]
counter = 0
for count in range(4):
  lm.setVelocity((30 / 100.0) * lm.getMaxVelocity())
  rm.setVelocity((30 / 100.0) * rm.getMaxVelocity())
  getEncoders(encObj[lm])
  lastEncReset[encObj[lm]] = encCount[encObj[lm]]
  while myRobot.step(timeStep) != -1 and (abs(((gps.getValues())[int(gpsIdxLst[int(counter - 1) + 1] - 1) + 1] - gpsTargetList[int(counter - 1) + 1]))) > 0.08:
    if gyroEnable:
      updateGyro()
    print(abs(((gps.getValues())[int(gpsIdxLst[int(counter - 1) + 1] - 1) + 1] - gpsTargetList[int(counter - 1) + 1])))
  lm.setVelocity((0 / 100.0) * lm.getMaxVelocity())
  rm.setVelocity((0 / 100.0) * rm.getMaxVelocity())
  initTime = myRobot.getTime()
  while myRobot.step(timeStep) != -1:
    if (myRobot.getTime() - initTime) * 1000.0 > 500:
      break
  lm.setVelocity((30 / 100.0) * lm.getMaxVelocity())
  rm.setVelocity(((-30) / 100.0) * rm.getMaxVelocity())
  saveAngle = getAngle()
  while myRobot.step(timeStep) != -1 and (((saveAngle - (getAngle())) % 360)) < 84:
    if gyroEnable:
      updateGyro()
    print(((saveAngle - (getAngle())) % 360))
  lm.setVelocity((0 / 100.0) * lm.getMaxVelocity())
  rm.setVelocity((0 / 100.0) * rm.getMaxVelocity())
  initTime = myRobot.getTime()
  while myRobot.step(timeStep) != -1:
    if (myRobot.getTime() - initTime) * 1000.0 > 500:
      break
  counter = (counter if isinstance(counter, Number) else 0) + 1
