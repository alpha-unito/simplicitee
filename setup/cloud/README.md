# SEV-SNP
## Host
- kernel >= 6.16.1 (tested on 6.17)
- OS (tested on Ubuntu 22.04.5 LTS)
- PSP firmware > 1.55 (tested on 1.55.49)
- QEMU (tested on `https://github.com/AMDESE/qemu.git` commit `afe54d06015d3c90b4b745e468ee3317c5513de8`)
- OVMF (tested on `https://github.com/AMDESE/ovmf.git` commit `fbe0805b2091393406952e84724188f8c1941837`)
## Guest
- kernel (tested on 6.14.0-33-generic)
- OS (tested on Ubuntu 25.04)


# TDX
## Host 
- kernel 6.8.0-1028-intel
- OS (tested on Ubuntu 24.04.3 LTS)
- TDX module --> major_version 1, minor_version 5, build_date 20240129, build_num 698
- OVMF, QEMU --> PPA setup_host of canonical

## Guest
- configuration from canonical 3.3
- kernel (tested on 6.14.0-33-generic) 
- OS (tested on Ubuntu 25.04)