<div align="center">

# THE FORCE

### Wireless wearable control of an omnidirectional robot

*Control through movement. No joystick. No computer required during operation.*

**Imperial College London · Dyson School of Design Engineering**  
Sensing and Internet of Things · 2026

![ESP32](https://img.shields.io/badge/ESP32-Embedded%20Control-333333?style=flat-square)
![ESP-NOW](https://img.shields.io/badge/ESP--NOW-Wireless-23649a?style=flat-square)
![IMU](https://img.shields.io/badge/MPU6050-4%20IMUs-c56b24?style=flat-square)
![Python](https://img.shields.io/badge/Python-Experimental%20Analysis-3776AB?style=flat-square)

<img src="tools/readMeAssets/Physical%20Proto.jpg"
     alt="The Force wearable glove and omnidirectional robot"
     width="100%">

**[Overview](#overview) · [Demonstration](#demonstration) · [Hardware](#hardware) · [System architecture](#system-architecture) · [Experiments](#experimental-evaluation) · [Reproduce results](#reproducing-the-results)**

</div>

---

## Overview

Inspired by the Force in Star Wars, this project explores how natural hand movements can be used to control a mobile robot remotely.

TheForce combines a wearable glove containing four inertial measurement units (IMUs) with a three-wheel omnidirectional robot. Finger configuration and wrist orientation are used to generate movement commands, which are transmitted wirelessly using ESP-NOW.

The final system operates independently of a computer, with sensing, signal processing and control performed directly on the embedded hardware.

<div align="center">

| **4 IMUs** | **50 Hz** | **24 channels** | **3 omni wheels** |
| :---: | :---: | :---: | :---: |
| Distributed sensing | Nominal sampling | Acceleration and angular velocity | Omnidirectional motion |

</div>

## Demonstration

<!-- VIDEO: replace VIDEO_URL and uncomment the following line after adding a thumbnail.
[![Watch the project demonstration](docs/media/video_thumbnail.jpg)](VIDEO_URL)
-->

*Video to be added*

## Hardware

<table>
  <tr>
    <th width="50%">Wearable controller</th>
    <th width="50%">Omnidirectional robot</th>
  </tr>
  <tr>
    <td align="center">
      <img src="tools/readMeAssets/Hand%20Labeled.png"
           alt="Annotated wearable glove"
           width="100%">
    </td>
    <td align="center">
      <img src="tools/readMeAssets/Robot%20labeled.png"
           alt="Annotated omnidirectional robot"
           width="100%">
    </td>
  </tr>
  <tr>
    <td align="center">
      ESP32-S3, four MPU6050 IMUs and TCA9548A I²C multiplexer
    </td>
    <td align="center">
      ESP32, three omni wheels and serial bus servo motors
    </td>
  </tr>
  <tr>
    <td align="center">
      Measures finger and wrist orientation
    </td>
    <td align="center">
      Receives commands and controls wheel speeds
    </td>
  </tr>
</table>

## System architecture

<div align="center">
  <img src="tools/readMeAssets/System%20Architecture.png"
       alt="System architecture showing sensing, signal processing,
       wireless communication and robot actuation"
       width="85%">
</div>

The glove processes acceleration and angular velocity measurements,
estimates orientation and uses threshold-based control to determine
the intended movement. The robot converts the received command
into individual wheel speeds.

## Control interface

| Hand input | Robot response |
|---|---|
| Open hand | Stop |
| Closed hand with directional tilt | Forward, backward, lateral or diagonal translation |
| Rotation posture with wrist twist | Clockwise or anticlockwise rotation |
| Communication timeout | Stop |

<!-- CONTROL PHOTO: add an annotated photograph of the hand positions here.
![Hand control configurations](docs/media/controls.jpg)
-->

## Experimental evaluation

The system was evaluated through controlled experiments and extended operational recordings. The analysis investigates sensor calibration, sampling, signal processing, hand configuration agreement, movement command agreement, wireless communication and robot motion.

Hand configuration and command agreement are evaluated independently. Command agreement describes the recorded controller output, not the physical accuracy of the robot's movement. Original directional results and retrospective corrections are retained separately.

## Reproducing the results

From the repository root, install the Python dependencies:

```bash
python -m pip install -r requirements.txt
```

Run the complete reproduction pipeline:

```bash
python -m analysis.reproduce_report --out figures/reproduced
```

The pipeline generates figures, numerical results, supporting tables and an input manifest from the recorded data. No physical hardware is required for offline analysis. Existing reproduction folders are preserved by creating a new numbered output directory.


## Repository guide

| Directory | Contents |
|---|---|
| [firmware/](firmware/) | Embedded firmware and radio diagnostics |
| [controller/](controller/) | Python development controller |
| [testing/](testing/) | Development experiments |
| [analysis/](analysis/) | Experimental analysis and figure generation |
| [data/](data/) | Original and historical experimental recordings |
| [figures/](figures/) | Generated figures and numerical results |


<div align="center">

**THE FORCE**  
Harry Warriner · Imperial College London

</div>
