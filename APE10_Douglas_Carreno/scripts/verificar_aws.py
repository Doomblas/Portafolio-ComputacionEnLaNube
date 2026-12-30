#!/usr/bin/env python3
"""Inventario y comprobaciones de seguridad de recursos existentes: solo lectura."""
import argparse,datetime as dt,json,os,pathlib,subprocess,sys

def main():
    p=argparse.ArgumentParser();p.add_argument("--region",default="us-east-1");p.add_argument("--ec2",required=True);p.add_argument("--rds",required=True);p.add_argument("--port",type=int,default=80);p.add_argument("--output",default="evidencias/aws/topologia.json");a=p.parse_args()
    def aws(*args):
        return json.loads(subprocess.check_output(["aws","--region",a.region,"--no-cli-pager",*args,"--output","json"],text=True))
    e=aws("ec2","describe-instances","--instance-ids",a.ec2)["Reservations"][0]["Instances"][0]
    d=aws("rds","describe-db-instances","--db-instance-identifier",a.rds)["DBInstances"][0]
    vpc=e["VpcId"]; dvpc=d["DBSubnetGroup"]["VpcId"]; appsg={g["GroupId"] for g in e["SecurityGroups"]}; dbsg={g["VpcSecurityGroupId"] for g in d["VpcSecurityGroups"]}
    ids=list(dict.fromkeys([e["SubnetId"],*[i["SubnetIdentifier"] for i in d["DBSubnetGroup"]["Subnets"]]]))
    subnets=aws("ec2","describe-subnets","--subnet-ids",*ids)["Subnets"]
    rt=aws("ec2","describe-route-tables","--filters",f"Name=vpc-id,Values={vpc}")["RouteTables"]
    sg=aws("ec2","describe-security-groups","--group-ids",*sorted(appsg|dbsg))["SecurityGroups"]
    routes={}
    for subnet in subnets:
        sid=subnet["SubnetId"]
        selected=next((t for t in rt if any(x.get("SubnetId")==sid for x in t["Associations"])),None) or next((t for t in rt if any(x.get("Main") for x in t["Associations"])),None)
        routes[sid]={"cidr":subnet["CidrBlock"],"az":subnet["AvailabilityZone"],"route_table":selected["RouteTableId"] if selected else None,
                     "routes":selected["Routes"] if selected else []}
    def igw(sid):return any(r.get("DestinationCidrBlock")=="0.0.0.0/0" and r.get("GatewayId","").startswith("igw-") and r.get("State")=="active" for r in routes[sid]["routes"])
    def any_igw(sid):return any(r.get("GatewayId","").startswith("igw-") and r.get("State")=="active" for r in routes[sid]["routes"])
    dbrules=[x for g in sg if g["GroupId"] in dbsg for x in g["IpPermissions"]]
    def only_app(rule):
        refs={x["GroupId"] for x in rule.get("UserIdGroupPairs",[]) if "GroupId" in x}
        return rule["IpProtocol"]=="tcp" and rule.get("FromPort")==3306 and rule.get("ToPort")==3306 and bool(refs) and refs<=appsg and not any(rule.get(k) for k in ("IpRanges","Ipv6Ranges","PrefixListIds"))
    def allows_port(rule):
        return rule["IpProtocol"]=="-1" or (rule["IpProtocol"]=="tcp" and rule.get("FromPort",65536)<=a.port<=rule.get("ToPort",-1))
    app_rules=[x for g in sg if g["GroupId"] in appsg for x in g["IpPermissions"]]
    private_sids=ids[1:] if ids[0]==e["SubnetId"] else ids
    dbsids=[i["SubnetIdentifier"] for i in d["DBSubnetGroup"]["Subnets"]]
    checks={
      "misma_vpc":vpc==dvpc,
      "ec2_running":e["State"]["Name"]=="running",
      "ec2_subred_publica":bool(e.get("PublicIpAddress")) and igw(e["SubnetId"]),
      "puerto_app_permitido_por_sg":any(allows_port(x) for x in app_rules),
      "rds_mysql":d["Engine"]=="mysql" and d["Endpoint"]["Port"]==3306,
      "rds_available":d["DBInstanceStatus"]=="available",
      "rds_no_publico":d["PubliclyAccessible"] is False,
      "rds_subredes_privadas":e["SubnetId"] not in dbsids and all(routes[x]["route_table"] and not any_igw(x) for x in dbsids),
      "db_subnet_group_dos_az":len({routes[x]["az"] for x in dbsids})>=2,
      "sg_rds_solo_tcp3306_desde_sg_ec2":bool(dbrules) and all(only_app(x) for x in dbrules),
    }
    allowed=[{"group":g["GroupId"],"rules":g["IpPermissions"]} for g in sg if g["GroupId"] in dbsg]
    volume_ids=[x["Ebs"]["VolumeId"] for x in e.get("BlockDeviceMappings",[]) if "Ebs" in x]
    vols=aws("ec2","describe-volumes","--volume-ids",*volume_ids)["Volumes"] if volume_ids else []
    natgw=sorted({r["NatGatewayId"] for sid in dbsids for r in routes[sid]["routes"] if r.get("NatGatewayId") and r.get("State")=="active"})
    result={"utc":dt.datetime.now(dt.timezone.utc).isoformat(),"region":a.region,"vpc":vpc,"checks":checks,
      "ec2":{"id":e["InstanceId"],"type":e["InstanceType"],"subnet":e["SubnetId"],"az":e["Placement"]["AvailabilityZone"],"public_ip":e.get("PublicIpAddress"),"security_groups":sorted(appsg),"ebs":[{"size_gib":v["Size"],"type":v["VolumeType"]} for v in vols]},
      "rds":{"id":d["DBInstanceIdentifier"],"class":d["DBInstanceClass"],"engine":d["Engine"],"version":d["EngineVersion"],"multi_az":d["MultiAZ"],"available":d["DBInstanceStatus"],"public":d["PubliclyAccessible"],"storage_gib":d["AllocatedStorage"],"storage_type":d["StorageType"],"az":d["AvailabilityZone"],"dbsubnetgroup":d["DBSubnetGroup"]["DBSubnetGroupName"],"subnets":dbsids,"security_groups":sorted(dbsg),"endpoint":d["Endpoint"]["Address"],"port":d["Endpoint"]["Port"]},
      "subnets":routes,"rds_ingress":allowed,"nat_en_rutas_privadas":natgw,
      "url":f"http://{e.get('PublicIpAddress')}{'' if a.port==80 else ':'+str(a.port)}" if e.get("PublicIpAddress") else None}
    path=pathlib.Path(a.output);path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result,indent=2));return 0 if all(checks.values()) else 2
if __name__=="__main__":sys.exit(main())
