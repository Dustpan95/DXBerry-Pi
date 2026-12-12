DXBerry-Pi
1. Open START-HERE.html in a browser and save dxberry.txt beside it, or rename dxberry.txt.example to dxberry.txt and set PASSWORD in a plain text editor. Keep only one copy of your password file.
2. Put this drive in the Pi, connect Ethernet with internet access, power on. First boot takes 5-8 minutes.
3. Open https://<the Pi's address>/ and sign in as dietpi with your PASSWORD. Use the LAN trust instructions in the project README to trust this station's certificate.
4. In Menu > Station > Radios, register the sound card and any CAT or PTT interface you connected. Select your rig model and PTT method. An audio-only interface can be used without CAT.
5. Open Programs to install a digital-mode application. Use Choose a program or Switch program on the radio card. Graywolf APRS has its own web interface on port 8080.
dxberry-status.txt is written to this partition after every run, successful or not: it lists what was
applied and any step that failed. dxberry-ERROR.txt appears only when dxberry.txt itself could not be used.
If the Pi does not come up at the address you set, read dxberry-ERROR.txt on this partition first: it names the exact dxberry.txt line that was rejected.

The operator guide covers programs, radio profiles, logging and updates:
https://github.com/Dustpan95/DXBerry-Pi/blob/main/docs/operator-guide.md

DXBerry-Pi is built on DietPi (dietpi.com) and Graywolf (github.com/chrissnell/graywolf), both GPL-2.0.
Put together for fun by W0BTE; suggestions welcome at github.com/Dustpan95/DXBerry-Pi.
