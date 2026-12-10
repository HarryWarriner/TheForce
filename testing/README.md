# Testing

This directory contains the experimental testing scripts used throughout the development and evaluation of the glove and robot.

## Development

The development directory contains legacy testing scripts designed for the original Python-based controller. These are retained for transparency and experimental reproducibility but are not required to operate the final system.

## Embedded

The embedded directory contains testing scripts used to evaluate the standalone controller, including command accuracy, wireless communication, failsafe behaviour and extended operational recordings.

## Running Tests

Run the following commands from the repository root to view the available tests and arguments:

```
python -m testing.development.runner --help
python -m testing.embedded.runner --help
```

These scripts are intended for experimental testing, not normal robot operation. Disconnect the motors when conducting sensing, command-only and communication tests. The embedded logger cannot stop the robot.