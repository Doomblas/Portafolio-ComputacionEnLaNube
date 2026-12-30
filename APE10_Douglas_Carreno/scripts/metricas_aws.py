#!/usr/bin/env python3
"""Recoge métricas de CloudWatch existentes sin modificar recursos."""
import argparse,datetime as dt,json,pathlib,subprocess
p=argparse.ArgumentParser();p.add_argument("--region",default="us-east-1");p.add_argument("--ec2",required=True);p.add_argument("--rds",required=True);p.add_argument("--minutes",type=int,default=60);p.add_argument("--output",default="evidencias/aws/metricas.json");a=p.parse_args()
end=dt.datetime.now(dt.timezone.utc);start=end-dt.timedelta(minutes=a.minutes)
spec=[("AWS/EC2","InstanceId",a.ec2,"CPUUtilization","Average"),("AWS/EC2","InstanceId",a.ec2,"NetworkIn","Sum"),("AWS/EC2","InstanceId",a.ec2,"NetworkOut","Sum"),("AWS/RDS","DBInstanceIdentifier",a.rds,"CPUUtilization","Average"),("AWS/RDS","DBInstanceIdentifier",a.rds,"DatabaseConnections","Average"),("AWS/RDS","DBInstanceIdentifier",a.rds,"FreeableMemory","Average"),("AWS/RDS","DBInstanceIdentifier",a.rds,"FreeStorageSpace","Average")]
result={"start":start.isoformat(),"end":end.isoformat(),"region":a.region,"metrics":[]}
for ns,key,val,metric,stat in spec:
 cmd=["aws","--region",a.region,"--no-cli-pager","cloudwatch","get-metric-statistics","--namespace",ns,"--metric-name",metric,"--dimensions",f"Name={key},Value={val}","--start-time",start.isoformat(),"--end-time",end.isoformat(),"--period","300","--statistics",stat,"--output","json"]
 try:
  data=json.loads(subprocess.check_output(cmd,text=True));points=sorted(data["Datapoints"],key=lambda x:x["Timestamp"]);result["metrics"].append({"namespace":ns,"metric":metric,"statistic":stat,"datapoints":points,"status":"observado" if points else "sin datos"})
 except subprocess.CalledProcessError as e:result["metrics"].append({"namespace":ns,"metric":metric,"status":"error AWS CLI","code":e.returncode})
path=pathlib.Path(a.output);path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(result,indent=2)+"\n");print(json.dumps(result,indent=2))
