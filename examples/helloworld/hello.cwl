cwlVersion: v1.2
class: CommandLineTool
baseCommand: [ "cp" ]
arguments:
- position: 1
  valueFrom: "$(inputs.file)"
- position: 2
  valueFrom: "." 
inputs:
  file:
    type: File
outputs:
  res:
    type: File
    outputBinding:
      glob: "$(inputs.file.basename)"
