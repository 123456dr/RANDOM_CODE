// 
#include<bits/stdc++.h>
using namespace std;
#define int long long

void solve(){
    int n;
    int tt = 1;
    while(cin>>n && n>=0){
        if(!tt)cout<<endl;
        tt  = 0;      
        if(n % 7 == 0)cout<<"Hello World!\n";
        else if(((n%7)&1))cout<<"Hello World!\nHello World!\n";
        else cout<<"Hello World!\nHello World!\nHello World!\n";
    }
}

signed main(){
    ios::sync_with_stdio(0);
    cin.tie(0);int t = 1;
    //cin>>t;
    while(t--)solve();
    return 0;
}