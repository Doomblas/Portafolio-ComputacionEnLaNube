#!/usr/bin/env python3
import argparse,csv,decimal,pathlib
D=decimal.Decimal
p=argparse.ArgumentParser();p.add_argument("--horas",type=D,default=D("730"));p.add_argument("--ebs",type=D,default=D("10"));p.add_argument("--rds-gb",type=D,default=D("20"));p.add_argument("--nat",action="store_true");p.add_argument("--nat-gb",type=D,default=D(0));p.add_argument("--output",default="evidencias/costos.csv");a=p.parse_args()
rows=[("EC2 t3.micro Linux",a.horas,D(".0104"),"hora"),("EBS gp3",a.ebs,D(".08"),"GB-mes"),("RDS MySQL db.t3.micro Single-AZ",a.horas,D(".017"),"hora"),("RDS gp3",a.rds_gb,D(".115"),"GB-mes"),("IPv4 publica EC2",a.horas,D(".005"),"hora")]
if a.nat: rows += [("NAT Gateway zonal",a.horas,D(".045"),"hora"),("IPv4 publica NAT",a.horas,D(".005"),"hora"),("Datos procesados NAT",a.nat_gb,D(".045"),"GB")]
total=sum(q*v for _,q,v,_ in rows);fmt=lambda v:str(v.quantize(D(".01"),rounding=decimal.ROUND_HALF_UP))
path=pathlib.Path(a.output);path.parent.mkdir(parents=True,exist_ok=True)
with path.open("w",newline="") as f:
 w=csv.writer(f);w.writerow(["recurso","cantidad","tarifa_USD","unidad","subtotal_USD"])
 for name,qty,rate,unit in rows:w.writerow([name,qty,rate,unit,fmt(qty*rate)])
 w.writerow(["TOTAL","","","",fmt(total)])
print(path.read_text(),end="")
